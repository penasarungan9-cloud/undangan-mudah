"""Lapisan HTTP tipis di atas http.server: request, response, routing."""
import mimetypes
import os
import re
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote_plus, urlparse

from . import core, db


class Req:
    __slots__ = ("method", "path", "query", "form", "files", "user", "conn",
                 "params", "ip", "cookies", "headers", "raw_query")

    def __init__(self, method, path, query, form, files, user, conn, params,
                 ip, cookies, headers, raw_query):
        self.method = method
        self.path = path
        self.query = query
        self.form = form
        self.files = files
        self.user = user
        self.conn = conn
        self.params = params
        self.ip = ip
        self.cookies = cookies
        self.headers = headers
        self.raw_query = raw_query

    def get(self, key, default=""):
        return self.form.get(key, self.query.get(key, default))

    @property
    def csrf(self):
        return self.user["_csrf"] if self.user else ""


class Resp:
    def __init__(self, status=200, body=b"", headers=None):
        self.status = status
        self.body = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.headers = headers or {}


def html(body, status=200, headers=None):
    h = {"Content-Type": "text/html; charset=utf-8"}
    h.update(headers or {})
    return Resp(status, body, h)


def json_resp(payload, status=200):
    import json
    return Resp(status, json.dumps(payload).encode("utf-8"),
                {"Content-Type": "application/json; charset=utf-8"})


def redirect(location, status=303):
    return Resp(status, b"", {"Location": location, "Content-Type": "text/plain"})


def back(path, ok=None, err=None, extra=""):
    from urllib.parse import urlencode
    q = {}
    if ok:
        q["ok"] = ok
    if err:
        q["err"] = err
    url = path + ("?" + urlencode(q) if q else "") + extra
    return redirect(url)


class Abort(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = "ukita/1.0"
    protocol_version = "HTTP/1.1"
    router = None          # diisi app.py
    static_dir = core.STATIC_DIR
    upload_dir = core.UPLOAD_DIR

    # ---------------- plumbing ----------------
    def _send(self, resp):
        body = resp.body if isinstance(resp.body, bytes) else resp.body.encode()
        self.send_response(resp.status)
        default_headers = {"Content-Length": str(len(body)),
                           "X-Content-Type-Options": "nosniff",
                           "X-Frame-Options": "SAMEORIGIN",
                           "Referrer-Policy": "strict-origin-when-cross-origin"}
        for k, v in resp.headers.items():
            self.send_header(k, v)
        for k, v in default_headers.items():
            if k.lower() not in {h.lower() for h in resp.headers}:
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _client_ip(self):
        fwd = self.headers.get("X-Forwarded-For", "")
        return (fwd.split(",")[0].strip() if fwd else self.client_address[0]) or "?"

    def _cookies(self):
        out = {}
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = unquote_plus(v.strip())
        return out

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > core.MAX_BODY:
            raise Abort("Body request terlalu besar.", 413)
        return self.rfile.read(length) if length else b""

    def _serve_static(self, path):
        rel = path[len("/static/"):]
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", rel) or ".." in rel:
            return Resp(404, b"not found", {"Content-Type": "text/plain"})
        full = os.path.join(self.static_dir, rel)
        if not os.path.isfile(full):
            return Resp(404, b"not found", {"Content-Type": "text/plain"})
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        return Resp(200, data, {"Content-Type": ctype,
                                "Cache-Control": "public, max-age=300"})

    def _serve_media(self, path):
        name = path[len("/media/"):]
        if not core.MEDIA_RE.match(name):
            return Resp(404, b"not found", {"Content-Type": "text/plain"})
        full = os.path.join(self.upload_dir, name)
        if not os.path.isfile(full):
            return Resp(404, b"not found", {"Content-Type": "text/plain"})
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        return Resp(200, data, {"Content-Type": ctype,
                                "Cache-Control": "public, max-age=86400"})

    # ---------------- dispatch ----------------
    def _handle(self, method):
        t0 = time.time()
        conn = db.connect()
        try:
            parsed = urlparse(self.path)
            path = parsed.path or "/"
            if path.startswith("/static/"):
                return self._serve_static(path)
            if path.startswith("/media/"):
                return self._serve_media(path)

            form, files = {}, {}
            if method == "POST":
                body = self._read_body()
                ctype = self.headers.get("Content-Type", "")
                if ctype.startswith("multipart/form-data"):
                    form, files = core.parse_multipart(body, ctype)
                elif ctype.startswith("application/x-www-form-urlencoded"):
                    form = core.parse_qs(body.decode("utf-8", "replace"))
                elif body:
                    raise Abort("Content-Type tidak didukung.", 415)

            cookies = self._cookies()
            token = cookies.get("ukita_sid", "")
            row = core.load_session(conn, token)
            user = None
            if row:
                user = dict(row)
                user["_csrf"] = row["csrf"]

            query = core.parse_qs(parsed.query)
            req = Req(method, path, query, form, files, user, conn, {},
                      self._client_ip(), cookies, self.headers, parsed.query)

            match = self.router.match(method, path)
            if match is None:
                return html(render_404(req), 404)
            fn, params = match
            req.params = params
            if method == "POST" and not getattr(fn, "no_csrf", False):
                check_csrf(req)
            return fn(req)
        except Abort as e:
            body = (f"<h1>{e.status}</h1><p>{core.esc(e.message)}</p>"
                    f'<p><a href="/">Kembali</a></p>')
            return html(core.layout_page("Gagal", body, None), e.status)
        except Exception:
            traceback.print_exc()
            return html("<!doctype html><h1>500</h1><p>Terjadi kesalahan internal."
                        "</p>", 500)
        finally:
            conn.close()
            try:
                dur = (time.time() - t0) * 1000
                if not self.path.startswith("/static") and not self.path.startswith("/media"):
                    print(f"{method} {self.path[:70]} -> done {dur:.0f}ms", flush=True)
            except Exception:
                pass

    def do_GET(self):
        self._send(self._handle("GET"))

    def do_HEAD(self):
        self._send(self._handle("GET"))

    def do_POST(self):
        self._send(self._handle("POST"))

    def log_message(self, fmt, *args):
        pass


def check_csrf(req):
    if not req.user:
        raise Abort("Sesi habis, silakan masuk lagi.", 403)
    sent = req.form.get("_csrf") or req.headers.get("X-CSRF") or ""
    import hmac as _h
    if not _h.compare_digest(str(sent), str(req.user["_csrf"])):
        raise Abort("Token keamanan tidak cocok. Muat ulang halaman lalu coba lagi.", 403)


def origin_ok(req):
    """Cek Origin untuk form pra-login (tanpa sesi/CSRF)."""
    origin = req.headers.get("Origin")
    if not origin:
        return True
    from urllib.parse import urlparse as _u
    return _u(origin).netloc == (req.headers.get("Host") or "")


def render_404(req):
    body = """<h1 style="font-size:1.4rem">Halaman tidak ditemukan</h1>
<p class="muted">Alamat yang kamu buka tidak ada.</p>
<p><a class="btn" href="/">Ke halaman utama</a></p>"""
    return core.layout_page("404", body, req.user)


class Router:
    def __init__(self):
        self.exact = {}
        self.patterns = []

    def add(self, method, path, fn):
        self.exact[(method, path)] = fn

    def add_re(self, method, pattern, fn):
        self.patterns.append((method, re.compile("^" + pattern + "$"), fn))

    def match(self, method, path):
        fn = self.exact.get((method, path))
        if fn:
            return fn, {}
        for m, rx, fn in self.patterns:
            if m != method:
                continue
            hit = rx.match(path)
            if hit:
                return fn, hit.groupdict()
        return None


def serve(port=8090, host="127.0.0.1", router=None):
    Handler.router = router
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    print(f"server jalan di http://{host}:{port}", flush=True)
    httpd.serve_forever()


def no_csrf(fn):
    fn.no_csrf = True
    return fn