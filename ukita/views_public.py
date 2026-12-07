"""Halaman publik: landing, daftar, masuk, undangan tamu, RSVP."""
import re

from . import brand, core, db, invite, plans, web
from .web import Abort, Resp, html, redirect, back

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _shell_card(title, body, user=None):
    return core.layout_page(title, f'<section class="card narrow">{body}</section>', user)


# --------------------------------------------------------------------------
# landing
# --------------------------------------------------------------------------
def landing(req):
    settings = db.get_settings(req.conn)
    brand_name = brand.name(settings)
    tpls = invite.scan_templates()
    rows = {r["code"]: dict(r) for r in req.conn.execute("SELECT * FROM templates")}

    cards = []
    for t in tpls:
        row = rows.get(t["code"], {})
        if row and not row.get("is_active", 1):
            continue
        premium = row.get("is_premium", t["is_premium"])
        cards.append(f"""<article class="tcard">
  <div class="swatch" style="background:linear-gradient(140deg,{core.esc(t['palette']['bg'])},{core.esc(t['palette']['accent'])} 70%,{core.esc(t['palette']['surface'])})">
    <span style="color:{core.esc(t['palette']['accent_text'])}">{core.esc(t['name'][:1])}</span></div>
  <h4>{core.esc(row.get('name') or t['name'])}</h4>
  <p class="muted small">{core.esc(row.get('category') or t['category'])}
    · {'Premium' if premium else 'Gratis'}</p>
</article>""")
    price = (settings.get("price_premium") or "").strip()
    price_line = (f"Premium {core.rupiah(price)} sekali bayar per undangan."
                  if price.isdigit() else
                  "Harga premium belum diatur (menunggu keputusan Board).")
    plan_cards = []
    for p in plans.list_plans(req.conn, only_active=True):
        harga = core.rupiah(p["price"]) if p["price"] > 0 else "belum diatur"
        plan_cards.append(f"""<div class="feat"><b>{core.esc(p['name'])}</b>
      <p class="muted small">{p['quota_invitations']} undangan premium ·
      {p['duration_days']} hari · <b>{core.esc(harga)}</b></p></div>""")
    body = f"""
<section class="hero">
  <p class="kicker">Undangan digital</p>
  <h1>{core.esc(brand_name)}</h1>
  <p class="lead">{core.esc(brand.tagline(settings))}</p>
  <p><a class="btn" href="/register">Buat undangan gratis</a>
     <a class="btn ghost" href="/login">Masuk</a></p>
</section>

<section class="sec-l">
  <h2>Yang kamu dapat</h2>
  <div class="grid3">
    <div class="feat"><b>Hitung mundur &amp; peta</b><p class="muted small">Tanggal acara, countdown, dan peta lokasi yang langsung bisa dibuka tamu di HP.</p></div>
    <div class="feat"><b>Galeri, amplop, musik</b><p class="muted small">Upload foto, tampilkan rekening/QRIS, dan pilih lagu dari file atau link YouTube.</p></div>
    <div class="feat"><b>RSVP &amp; ucapan</b><p class="muted small">Tamu konfirmasi hadir dan menulis ucapan; semua tersimpan di dashboardmu.</p></div>
  </div>
</section>

<section class="sec-l">
  <h2>Template</h2>
  <p class="muted small">{core.esc(price_line)}</p>
  <div class="grid4">{''.join(cards) or '<p class="muted">Belum ada template terpasang.</p>'}</div>
</section>

<section class="sec-l">
  <h2>Dua cara beli</h2>
  <div class="grid3">
    <div class="feat"><b>Per undangan</b><p class="muted small">Bayar sekali untuk satu undangan
      premium. {core.esc(price_line)}</p></div>
    <div class="feat"><b>Paket akun</b><p class="muted small">Beli kuota beberapa undangan premium
      sekaligus dengan masa aktif lebih panjang.</p></div>
  </div>
  {('<h3>Paket akun tersedia</h3><div class="grid3">' + ''.join(plan_cards) + '</div>') if plan_cards else '<p class="muted small">Belum ada paket akun yang dibuka admin.</p>'}
</section>

<section class="sec-l">
  <h2>Cara kerjanya</h2>
  <ol class="steps">
    <li>Daftar dengan email, lalu buat undangan dan pilih template.</li>
    <li>Isi data acara, upload foto, atur musik dan amplop digital.</li>
    <li>Sebar link <code>/u/slug-undanganmu</code> ke tamu — atau tambahkan <code>?to=Nama</code> untuk sapaan personal.</li>
  </ol>
  <p class="muted small">Versi 1 masih dalam pengembangan internal: pembayaran premium diverifikasi manual oleh admin,
  dan belum ada klaim/testimoni pelanggan karena produk belum dirilis.</p>
</section>"""
    return html(core.layout_page("Undangan digital", body, req.user))


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------
def register_get(req):
    if req.user:
        return redirect("/dashboard")
    return html(_shell_card("Daftar", _form_register(req), req.user))


def _form_register(req, err=""):
    flash = core.flash_from_query(req.query) or (f'<div class="alert err">{core.esc(err)}</div>' if err else "")
    return f"""{flash}
<h1>Buat akun</h1>
<p class="muted small">Cukup email dan kata sandi. Undangan pertamamu bisa dibuat langsung setelah daftar.</p>
<form method="post" action="/register" class="stack">
  <label>Nama kamu<input name="name" required maxlength="60" value="{core.esc(req.form.get('name',''))}"></label>
  <label>Email<input name="email" type="email" required maxlength="120" value="{core.esc(req.form.get('email',''))}"></label>
  <label>Kata sandi<input name="password" type="password" required minlength="8" autocomplete="new-password">
    <span class="muted small">Minimal 8 karakter.</span></label>
  <button class="btn" type="submit">Daftar</button>
</form>
<p class="small muted">Sudah punya akun? <a href="/login">Masuk</a></p>"""


def register_post(req):
    if not web.origin_ok(req):
        raise Abort("Permintaan ditolak (origin tidak cocok).", 403)
    name = (req.form.get("name") or "").strip()
    email = (req.form.get("email") or "").strip().lower()
    password = req.form.get("password") or ""
    if not core.rate_limit("reg:" + req.ip, 10, 600):
        raise Abort("Terlalu banyak percobaan. Coba lagi nanti.", 429)
    if len(name) < 2:
        return html(_shell_card("Daftar", _form_register(req, "Nama minimal 2 karakter."), req.user), 400)
    if not EMAIL_RE.match(email):
        return html(_shell_card("Daftar", _form_register(req, "Format email tidak valid."), req.user), 400)
    if len(password) < 8:
        return html(_shell_card("Daftar", _form_register(req, "Kata sandi minimal 8 karakter."), req.user), 400)
    if req.conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        return html(_shell_card("Daftar", _form_register(req, "Email sudah terdaftar. Coba masuk."), req.user), 409)
    cur = req.conn.execute(
        "INSERT INTO users(email,password_hash,name,role,created_at) VALUES(?,?,?,'user',?)",
        (email, core.hash_password(password), name, db.now()))
    req.conn.commit()
    uid = cur.lastrowid
    token, _ = core.create_session(req.conn, uid, req.ip)
    resp = back("/dashboard", ok="Akun dibuat. Selamat datang!")
    resp.headers["Set-Cookie"] = _cookie(token, req)
    db.audit(uid, "register", email)
    return resp


def _cookie(token, req=None):
    from urllib.parse import quote
    # Tambah Secure hanya kalau permintaan datang lewat HTTPS (mis. di balik
    # tunnel/proxy). Di localhost HTTP biasa tidak dipasang supaya sesi tetap
    # jalan saat pengujian.
    secure = ""
    if req is not None:
        proto = (req.headers.get("X-Forwarded-Proto") or "").lower()
        if proto == "https" or "proto=https" in (req.headers.get("Forwarded") or "").lower():
            secure = "; Secure"
    return (f"ukita_sid={quote(token)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=259200{secure}")


def login_get(req):
    if req.user:
        return redirect("/admin" if req.user["role"] == "admin" else "/dashboard")
    flash = core.flash_from_query(req.query)
    body = f"""{flash}
<h1>Masuk</h1>
<form method="post" action="/login" class="stack">
  <label>Email<input name="email" type="email" required autofocus value="{core.esc(req.query.get('email',''))}"></label>
  <label>Kata sandi<input name="password" type="password" required autocomplete="current-password"></label>
  <button class="btn" type="submit">Masuk</button>
</form>
<p class="small muted">Belum punya akun? <a href="/register">Daftar</a></p>"""
    return html(_shell_card("Masuk", body, req.user))


def login_post(req):
    if not web.origin_ok(req):
        raise Abort("Permintaan ditolak (origin tidak cocok).", 403)
    email = (req.form.get("email") or "").strip().lower()
    password = req.form.get("password") or ""
    key = f"login:{req.ip}:{email}"
    if not core.rate_limit(key, 10, 900):
        raise Abort("Terlalu banyak percobaan masuk. Tunggu 15 menit.", 429)
    row = req.conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not core.verify_password(password, row["password_hash"]) or not row["is_active"]:
        db.audit(None, "login_failed", email)
        return back("/login", err="Email atau kata sandi salah.")
    core.reset_rate(key)
    core.purge_expired_sessions(req.conn)
    token, _ = core.create_session(req.conn, row["id"], req.ip)
    db.audit(row["id"], "login", email)
    target = "/admin" if row["role"] == "admin" else "/dashboard"
    resp = back(target, ok="Halo, " + row["name"] + "!")
    resp.headers["Set-Cookie"] = _cookie(token, req)
    return resp


def login_fail(req):
    return back("/login", err="Email atau kata sandi salah.")


def logout_post(req):
    core.destroy_session(req.conn, req.cookies.get("ukita_sid", ""))
    resp = back("/", ok="Kamu sudah keluar.")
    resp.headers["Set-Cookie"] = "ukita_sid=; Path=/; HttpOnly; Max-Age=0"
    return resp


# --------------------------------------------------------------------------
# halaman undangan
# --------------------------------------------------------------------------
def _invitation_row(conn, slug):
    row = conn.execute("SELECT * FROM invitations WHERE slug=?", (slug,)).fetchone()
    if not row:
        return None
    return dict(row)


def _template_row(conn, code):
    row = conn.execute("SELECT * FROM templates WHERE code=? AND is_active=1", (code,)).fetchone()
    return dict(row) if row else None


def invitation_view(req):
    slug = (req.params.get("slug") or "").lower()
    if not core.SLUG_RE.match(slug):
        raise Abort("Alamat undangan tidak valid.", 404)
    inv = _invitation_row(req.conn, slug)
    if not inv:
        raise Abort("Undangan tidak ditemukan.", 404)
    settings = db.get_settings(req.conn)
    owner = req.user and (req.user["id"] == inv["user_id"] or req.user["role"] == "admin")

    if inv["status"] == "suspended" and not owner:
        raise Abort("Undangan ini sedang tidak aktif.", 403)

    tpl = _template_row(req.conn, inv["template_code"])
    if not tpl:
        raise Abort("Template undangan tidak tersedia.", 500)
    meta = invite.get_meta(inv["template_code"])

    locked = bool(tpl["is_premium"]) and not core.premium_active(inv)
    if locked and not owner:
        return html(core.layout_page("Undangan premium", f"""
<div class="card narrow"><h1>Undangan belum aktif</h1>
<p class="muted">Undangan ini memakai template premium yang menunggu verifikasi pembayaran.
Hubungi pemilik undangan kalau kamu merasa ini keliru.</p></div>""", None), 402)

    reseller = None
    if inv["reseller_id"]:
        rr = req.conn.execute("SELECT * FROM resellers WHERE id=?", (inv["reseller_id"],)).fetchone()
        reseller = dict(rr) if rr else None

    data = db.load_json(inv["data"])
    guest = (req.query.get("to") or "").strip()[:60]
    wishes = [dict(r) for r in req.conn.execute(
        "SELECT * FROM rsvp WHERE invitation_id=? ORDER BY id DESC LIMIT 60", (inv["id"],))]

    inv_ctx = dict(inv)
    inv_ctx["_csrf"] = core.rsvp_token(req.conn, slug)
    inv_ctx["_to"] = guest

    page = invite.render_invitation(inv_ctx, data, meta, reseller, settings, wishes, guest)

    if owner and (inv["status"] != "active" or locked):
        banner = []
        if inv["status"] != "active":
            banner.append("status: " + inv["status"])
        if locked:
            banner.append("template premium belum terverifikasi")
        note = ('<div style="position:fixed;top:0;left:0;right:0;z-index:50;'
                'background:#b8873b;color:#1a1208;font:12px/1.5 system-ui;'
                'padding:6px 10px;text-align:center">Pratinjau pemilik — '
                + core.esc(", ".join(banner)) + "</div>")
        page = page.replace("<body>", "<body>" + note, 1)

    if inv["status"] == "active" and not owner:
        req.conn.execute("UPDATE invitations SET views=views+1 WHERE id=?", (inv["id"],))
        req.conn.commit()
    return html(page)


def rsvp_post(req):
    slug = (req.params.get("slug") or "").lower()
    if not core.SLUG_RE.match(slug):
        return web.json_resp({"error": "Alamat tidak valid."}, 404)
    inv = _invitation_row(req.conn, slug)
    if not inv or inv["status"] != "active":
        return web.json_resp({"error": "Undangan tidak aktif."}, 404)
    if not core.check_rsvp_token(req.conn, slug, req.form.get("_csrf")):
        return web.json_resp({"error": "Token tidak valid, muat ulang halaman."}, 403)
    if not core.rate_limit("rsvp:" + req.ip, 20, 600):
        return web.json_resp({"error": "Terlalu banyak kiriman. Coba lagi nanti."}, 429)
    name = (req.form.get("name") or "").strip()
    if not (2 <= len(name) <= 80):
        return web.json_resp({"error": "Nama harus 2-80 karakter."}, 400)
    attendance = req.form.get("attendance")
    if attendance not in ("hadir", "tidak"):
        return web.json_resp({"error": "Pilih hadir atau tidak hadir."}, 400)
    guests = core.to_int(req.form.get("guests"), 1, 1, 10)
    message = (req.form.get("message") or "").strip()[:500]
    resp = web.json_resp
    req.conn.execute(
        "INSERT INTO rsvp(invitation_id,name,attendance,guests,message,ip,created_at) "
        "VALUES(?,?,?,?,?,?,?)",
        (inv["id"], name, attendance, guests, message, req.ip, db.now()))
    req.conn.commit()
    return web.json_resp({"ok": True, "name": name, "attendance": attendance,
                          "guests": guests, "message": message}, 201)


def logout_noop(req):
    return redirect("/")