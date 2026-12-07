"""Dashboard pengguna: daftar undangan, editor data, upload, tagihan."""
from . import core, db, invite, plans, web
from .web import Abort, Resp, html, redirect, back


# --------------------------------------------------------------------------
# guard
# --------------------------------------------------------------------------
def require_login(req):
    if not req.user:
        raise Abort("Silakan masuk dulu.", 401)
    return req.user


def own_invitation(req, inv_id):
    user = require_login(req)
    row = req.conn.execute("SELECT * FROM invitations WHERE id=?", (inv_id,)).fetchone()
    if not row:
        raise Abort("Undangan tidak ditemukan.", 404)
    if row["user_id"] != user["id"] and user["role"] != "admin":
        raise Abort("Undangan ini bukan milikmu.", 403)
    return dict(row)


def _data(inv):
    return db.load_json(inv["data"])


def _my_reseller(conn, user):
    if not user or user["role"] != "reseller":
        return None
    row = conn.execute("SELECT * FROM resellers WHERE user_id=?", (user["id"],)).fetchone()
    return dict(row) if row else None


def _status_chip(inv, tpl):
    if inv["status"] == "active":
        return '<span class="chip ok">Aktif</span>'
    if tpl and tpl["is_premium"] and not core.premium_active(inv):
        return '<span class="chip warn">Menunggu pembayaran</span>'
    if inv["status"] == "suspended":
        return '<span class="chip err">Ditangguhkan</span>'
    return '<span class="chip">Draf</span>'


# --------------------------------------------------------------------------
# dashboard
# --------------------------------------------------------------------------
def dashboard(req):
    user = require_login(req)
    q = req.query
    settings = db.get_settings(req.conn)
    reseller = _my_reseller(req.conn, user)

    rows = [dict(r) for r in req.conn.execute(
        "SELECT i.*, t.name tpl_name, t.is_premium tpl_premium, "
        "(SELECT COUNT(*) FROM rsvp r WHERE r.invitation_id=i.id) rsvp_count "
        "FROM invitations i LEFT JOIN templates t ON t.code=i.template_code "
        "WHERE i.user_id=? ORDER BY i.id DESC", (user["id"],))]

    cards = []
    for inv in rows:
        tpl = {"is_premium": inv["tpl_premium"]} if inv["tpl_name"] else None
        link = core.abs_url(f"/u/{inv['slug']}", settings)
        cards.append(f"""<article class="invcard">
  <div class="inv-h"><b>{core.esc(inv['title'])}</b>{_status_chip(inv, tpl)}</div>
  <p class="muted small">{core.esc(inv['tpl_name'] or inv['template_code'])}
     · {inv['views']} kunjungan · {inv['rsvp_count']} RSVP</p>
  <p class="link-row"><code>{core.esc(link)}</code>
     <button class="btn tiny" data-copy="{core.esc(link)}" type="button">Salin</button></p>
  <p class="row">
    <a class="btn tiny" href="/dashboard/i/{inv['id']}">Kelola</a>
    <a class="btn tiny ghost" href="{core.esc(link)}" target="_blank" rel="noopener">Lihat</a>
  </p>
</article>""")

    quota = (settings.get("plan_free_max_invitations") or "").strip()
    quota_note = (f"{len(rows)} dari {quota} undangan terpakai."
                  if quota.isdigit() else f"{len(rows)} undangan, tanpa batas di paket saat ini.")
    price = (settings.get("price_premium") or "").strip()
    my_plan = plans.plan_status(req.conn, user["id"])
    plan_line = (f"Paket akun aktif: <b>{core.esc(', '.join(my_plan['names']))}</b>, "
                 f"sisa kuota <b>{my_plan['quota_left']}</b> premium, sampai "
                 f"{core.esc(my_plan['expires_at'][:10])}."
                 if my_plan else
                 "Belum ada paket akun aktif. Kamu bisa beli kuota beberapa undangan sekaligus.")

    body = f"""
{core.flash_from_query(q)}
<div class="pagehead">
  <div><h1>Undangan Saya</h1><p class="muted small">{core.esc(quota_note)}</p></div>
  <a class="btn" href="/dashboard/new">+ Undangan baru</a>
</div>
{''.join(cards) or '<div class="card"><p class="muted">Belum ada undangan. Buat yang pertama — pilih template gratis dan langsung jadi.</p></div>'}
<div class="card">
  <h3>Paket premium</h3>
  <p class="muted small">{'Harga premium: ' + core.rupiah(price) + ' per undangan (transfer manual, diverifikasi admin).' if price.isdigit() else 'Harga premium belum diatur oleh admin. Kamu tetap bisa memakai 3 template gratis sepuasnya.'}</p>
  <p class="muted small">{plan_line}</p>
  <a class="btn ghost" href="/dashboard/billing">Lihat tagihan, paket akun &amp; unggah bukti</a>
</div>"""
    return html(core.layout_page("Undangan Saya", body, user, active="/dashboard"))


# --------------------------------------------------------------------------
# buat undangan
# --------------------------------------------------------------------------
def new_get(req):
    user = require_login(req)
    tpls = [dict(r) for r in req.conn.execute(
        "SELECT * FROM templates WHERE is_active=1 ORDER BY is_premium, sort, name")]
    opts = "".join(
        f'<label class="pick"><input type="radio" name="template_code" value="{core.esc(t["code"])}" '
        f'{"checked" if i == 0 else ""} required>'
        f'<span><b>{core.esc(t["name"])}</b><br>'
        f'<span class="muted small">{core.esc(t["category"])} · '
        f'{"Premium (perlu verifikasi bayar)" if t["is_premium"] else "Gratis"}</span></span></label>'
        for i, t in enumerate(tpls))
    body = f"""
{core.flash_from_query(req.query)}
<h1>Undangan baru</h1>
<form method="post" action="/dashboard/new" class="stack card">
  <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
  <label>Judul undangan (untuk dashboardmu)
    <input name="title" maxlength="80" required placeholder="Contoh: Pernikahan Aisyah &amp; Fajar"></label>
  <fieldset><legend>Pilih template</legend><div class="picks">{opts or '<p class="muted">Belum ada template aktif.</p>'}</div></fieldset>
  <button class="btn" type="submit">Buat undangan</button>
</form>"""
    return html(core.layout_page("Undangan baru", body, user, active="/dashboard"))


def new_post(req):
    user = require_login(req)
    title = (req.form.get("title") or "").strip()[:80]
    code = (req.form.get("template_code") or "").strip()
    settings = db.get_settings(req.conn)
    if len(title) < 3:
        return back("/dashboard/new", err="Judul minimal 3 karakter.")
    tpl = req.conn.execute("SELECT * FROM templates WHERE code=? AND is_active=1", (code,)).fetchone()
    if not tpl:
        return back("/dashboard/new", err="Template tidak ditemukan atau nonaktif.")

    quota = (settings.get("plan_free_max_invitations") or "").strip()
    if quota.isdigit() and user["role"] == "user":
        n = req.conn.execute("SELECT COUNT(*) c FROM invitations WHERE user_id=?",
                             (user["id"],)).fetchone()["c"]
        if n >= int(quota):
            return back("/dashboard", err="Batas jumlah undangan paketmu sudah tercapai.")

    reseller = _my_reseller(req.conn, user)
    premium = bool(tpl["is_premium"])
    cost = 0
    use_plan = False
    if premium and reseller:
        per = (settings.get("credits_per_premium") or "").strip() or "1"
        if not per.isdigit():
            return back("/dashboard/new", err="Jumlah kredit per template premium belum diatur admin.")
        cost = int(per)
        if cost <= 0:
            return back("/dashboard/new", err="Biaya kredit template premium belum diatur admin.")
        if reseller["credit_balance"] < cost:
            return back("/reseller", err="Saldo kredit tidak cukup untuk template premium ini.")
    elif premium:
        # Model jual kedua: kuota dari paket akun yang sudah diverifikasi admin.
        use_plan = plans.quota_left(req.conn, user["id"]) > 0

    slug = core.unique_slug(req.conn, title)
    cur = req.conn.execute(
        "INSERT INTO invitations(user_id,reseller_id,slug,template_code,title,data,status,"
        "premium_unlocked,created_at,updated_at) VALUES(?,?,?,?,?,'{}',?,?,?,?)",
        (user["id"], reseller["id"] if reseller else None, slug, code, title,
         "draft", 0, db.now(), db.now()))
    iid = cur.lastrowid
    unlocked_by_plan = False
    if cost:
        req.conn.execute("UPDATE resellers SET credit_balance=credit_balance-? WHERE id=?",
                         (cost, reseller["id"]))
        req.conn.execute(
            "INSERT INTO credit_ledger(reseller_id,delta,reason,invitation_id,created_at) "
            "VALUES(?,?,?,?,?)",
            (reseller["id"], -cost, "Aktivasi template premium", iid, db.now()))
        req.conn.execute(
            "UPDATE invitations SET premium_unlocked=1, premium_until=?, status='active' WHERE id=?",
            (core.premium_until_iso(settings), iid))
    elif use_plan and plans.consume_quota(req.conn, user["id"], "Buat undangan premium", iid):
        req.conn.execute(
            "UPDATE invitations SET premium_unlocked=1, premium_until=?, status='active' WHERE id=?",
            (core.premium_until_iso(settings), iid))
        unlocked_by_plan = True
    elif premium:
        req.conn.execute("UPDATE invitations SET status='pending_payment' WHERE id=?", (iid,))
    req.conn.commit()
    db.audit(user["id"], "invitation_create", f"{slug} ({code})")
    if unlocked_by_plan:
        return back(f"/dashboard/i/{iid}",
                    ok="Undangan premium aktif memakai 1 kuota paket akunmu.")
    return back(f"/dashboard/i/{iid}", ok="Undangan dibuat. Isi datanya di bawah.")


# --------------------------------------------------------------------------
# editor
# --------------------------------------------------------------------------
FIELD_LIMITS = {
    "name_a": 60, "name_b": 60, "name_a_full": 90, "name_b_full": 90,
    "name_a_parents": 120, "name_b_parents": 120, "cover_kicker": 40,
    "intro": 600, "closing": 600, "quote_text": 300, "quote_source": 80,
    "event_label": 40, "event_place": 160, "akad_place": 160,
    "maps_query": 200, "maps_link": 300, "event_time": 20, "akad_time": 20,
}


def editor(req):
    user = require_login(req)
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    tpl = req.conn.execute("SELECT * FROM templates WHERE code=?", (inv["template_code"],)).fetchone()
    settings = db.get_settings(req.conn)
    locked = bool(tpl and tpl["is_premium"]) and not core.premium_active(inv)
    banks = data.get("banks") or [{}]
    gallery = [f for f in (data.get("gallery") or []) if core.MEDIA_RE.match(f or "")]

    def v(key, default=""):
        return core.esc(data.get(key, default))

    bank_rows = "".join(f"""
  <div class="bankrow">
    <input name="bank_{i}_name" placeholder="Bank / e-wallet" maxlength="40" value="{core.esc(b.get('bank',''))}">
    <input name="bank_{i}_number" placeholder="Nomor rekening" maxlength="40" value="{core.esc(b.get('number',''))}">
    <input name="bank_{i}_holder" placeholder="Atas nama" maxlength="60" value="{core.esc(b.get('holder',''))}">
  </div>""" for i, b in enumerate(list(banks) + [{}, {}]))

    gal_html = "".join(f"""<figure class="thumb"><img src="/media/{core.esc(f)}" alt="">
  <button form="galf" name="file" value="{core.esc(f)}" class="x" type="submit" aria-label="Hapus foto">×</button></figure>"""
                       for f in gallery)

    qris = data.get("qris_file") or ""
    qris_html = (f'<img class="qrisprev" src="/media/{core.esc(qris)}" alt="QRIS">'
                 if core.MEDIA_RE.match(qris) else '<p class="muted small">Belum ada QRIS.</p>')
    music_type = data.get("music_type") or "none"

    premium_box = ""
    if locked:
        price = (settings.get("price_premium") or "").strip()
        sisa = plans.quota_left(req.conn, user["id"])
        pakai = ""
        if sisa > 0:
            pakai = f"""
  <form method="post" action="/dashboard/i/{inv['id']}/use-plan" class="inline">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <button class="btn tiny" type="submit">Pakai 1 kuota paket akun (sisa {sisa})</button>
  </form>"""
        cta = ('<a href="/dashboard/billing">Bayar per undangan</a> atau beli paket akun.'
               if price.isdigit() else
               'Harga premium belum diatur admin — <b>hubungi admin</b> untuk pembelian.')
        premium_box = f"""
<div class="alert warn"><b>Template premium terkunci.</b> Undangan ini belum bisa dibuka tamu
sampai pembayaran diverifikasi admin. Harga satuan: {core.rupiah(price) if price.isdigit() else 'belum diatur admin'}.
{cta}{pakai}</div>"""
    elif tpl and tpl["is_premium"]:
        sampai = (inv["premium_until"] or "")[:10]
        premium_box = ('<div class="alert ok">Template premium sudah aktif'
                       + (f' sampai {core.esc(sampai)}.' if sampai else '.') + '</div>')

    body = f"""
{core.flash_from_query(req.query)}
<div class="pagehead">
  <div><h1>{core.esc(inv['title'])}</h1>
    <p class="muted small">Link undangan: <code>/u/{core.esc(inv['slug'])}</code>
    · {core.esc(tpl['name'] if tpl else inv['template_code'])}</p></div>
  <div class="row">
    <a class="btn tiny ghost" href="/u/{core.esc(inv['slug'])}" target="_blank" rel="noopener">Pratinjau</a>
    <a class="btn tiny ghost" href="/dashboard">Kembali</a>
  </div>
</div>
{premium_box}

<form method="post" action="/dashboard/i/{inv['id']}/save" class="stack">
  <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
  <section class="card">
    <h3>Mempelai / yang diundang</h3>
    <div class="two">
      <label>Nama panggilan 1<input name="name_a" maxlength="60" value="{v('name_a')}"></label>
      <label>Nama panggilan 2<input name="name_b" maxlength="60" value="{v('name_b')}"></label>
      <label>Nama lengkap 1<input name="name_a_full" maxlength="90" value="{v('name_a_full')}"></label>
      <label>Nama lengkap 2<input name="name_b_full" maxlength="90" value="{v('name_b_full')}"></label>
      <label>Putra/putri dari 1<input name="name_a_parents" maxlength="120" value="{v('name_a_parents')}"></label>
      <label>Putra/putri dari 2<input name="name_b_parents" maxlength="120" value="{v('name_b_parents')}"></label>
    </div>
    <label>Teks kecil di atas nama<input name="cover_kicker" maxlength="40" value="{v('cover_kicker')}" placeholder="The Wedding Of"></label>
  </section>

  <section class="card">
    <h3>Acara</h3>
    <div class="two">
      <label>Judul acara utama<input name="event_label" maxlength="40" value="{v('event_label')}" placeholder="Resepsi"></label>
      <label>Tanggal &amp; jam (UTC)<input type="datetime-local" name="event_dt_raw" value="{v('event_dt')}"></label>
      <label>Jam (teks bebas)<input name="event_time" maxlength="20" value="{v('event_time')}" placeholder="10.00 - 14.00 WIB"></label>
      <label>Lokasi acara utama<input name="event_place" maxlength="160" value="{v('event_place')}"></label>
      <label>Tanggal akad (UTC)<input type="datetime-local" name="akad_dt_raw" value="{v('akad_dt')}"></label>
      <label>Jam akad<input name="akad_time" maxlength="20" value="{v('akad_time')}" placeholder="08.00 WIB"></label>
    </div>
    <label>Lokasi akad<input name="akad_place" maxlength="160" value="{v('akad_place')}"></label>
    <label>Kata kunci peta (nama gedung + kota)<input name="maps_query" maxlength="200" value="{v('maps_query')}" placeholder="Gedung Balai Kartini Jakarta"></label>
    <label>Link Google Maps (opsional)<input name="maps_link" maxlength="300" value="{v('maps_link')}" placeholder="https://maps.app.goo.gl/..."></label>
  </section>

  <section class="card">
    <h3>Teks undangan</h3>
    <label>Kalimat pembuka<textarea name="intro" rows="3" maxlength="600">{v('intro')}</textarea></label>
    <label>Kutipan (opsional)<textarea name="quote_text" rows="2" maxlength="300">{v('quote_text')}</textarea></label>
    <label>Sumber kutipan<input name="quote_source" maxlength="80" value="{v('quote_source')}"></label>
    <label>Kalimat penutup<textarea name="closing" rows="3" maxlength="600">{v('closing')}</textarea></label>
  </section>

  <section class="card">
    <h3>Amplop digital</h3>
    <p class="muted small">Isi rekening yang ingin ditampilkan (kosongkan kalau tidak perlu).</p>
    {bank_rows}
  </section>

  <button class="btn" type="submit">Simpan data undangan</button>
</form>

<section class="card">
  <h3>Foto utama &amp; galeri</h3>
  <form method="post" action="/dashboard/i/{inv['id']}/cover" enctype="multipart/form-data" class="inlineform">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input type="file" name="file" accept="image/*" required>
    <button class="btn tiny" type="submit">Unggah foto utama</button>
  </form>
  <form id="galf" method="post" action="/dashboard/i/{inv['id']}/gallery-del" class="inlineform">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
  </form>
  <p class="muted small">Foto dikompres otomatis (maks 8 MB per foto). Klik × untuk menghapus.</p>
  <div class="gal-edit">{gal_html or '<p class="muted small">Belum ada foto galeri.</p>'}</div>
  <form method="post" action="/dashboard/i/{inv['id']}/gallery" enctype="multipart/form-data" class="inlineform">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input type="file" name="file" accept="image/*" multiple required>
    <button class="btn tiny" type="submit">Tambah ke galeri</button>
  </form>
</section>

<section class="card">
  <h3>QRIS</h3>
  {qris_html}
  <form method="post" action="/dashboard/i/{inv['id']}/qris" enctype="multipart/form-data" class="inlineform">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input type="file" name="file" accept="image/*" required>
    <button class="btn tiny" type="submit">Unggah QRIS</button>
  </form>
</section>

<section class="card">
  <h3>Musik</h3>
  <form method="post" action="/dashboard/i/{inv['id']}/music" class="stack">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <label class="pick"><input type="radio" name="music_type" value="none" {"checked" if music_type == "none" else ""}> Tanpa musik</label>
    <label class="pick"><input type="radio" name="music_type" value="upload" {"checked" if music_type == "upload" else ""}> Pakai file yang sudah diunggah
      {('· <span class="muted small">' + core.esc(data.get('music_file','')) + '</span>') if data.get('music_file') else ''}</label>
    <label class="pick"><input type="radio" name="music_type" value="youtube" {"checked" if music_type == "youtube" else ""}> Link YouTube</label>
    <label>Link YouTube<input name="music_youtube" maxlength="300" value="{v('music_youtube')}" placeholder="https://youtu.be/xxxxxxxx"></label>
    <button class="btn tiny" type="submit">Simpan musik</button>
  </form>
  <form method="post" action="/dashboard/i/{inv['id']}/music-upload" enctype="multipart/form-data" class="inlineform">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input type="file" name="file" accept="audio/*" required>
    <button class="btn tiny ghost" type="submit">Unggah file audio (maks 15 MB)</button>
  </form>
</section>

<section class="card">
  <h3>Status &amp; sebar</h3>
  <p>Status: <b>{core.esc(inv['status'])}</b>{' · premium aktif' if core.premium_active(inv) else (' · premium kedaluwarsa' if inv['premium_unlocked'] else '')}</p>
  <p class="muted small">Link personal: <code>/u/{core.esc(inv['slug'])}?to=Nama Tamu</code></p>
  <div class="row">
    <form method="post" action="/dashboard/i/{inv['id']}/activate">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <button class="btn tiny" type="submit">Aktifkan &amp; siap disebar</button>
    </form>
    <a class="btn tiny ghost" href="/dashboard/billing">Unggah bukti bayar</a>
    <form method="post" action="/dashboard/i/{inv['id']}/delete" onsubmit="return confirm('Hapus undangan ini permanen?')">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <button class="btn tiny danger" type="submit">Hapus</button>
    </form>
  </div>
</section>"""
    return html(core.layout_page(inv["title"], body, user, active="/dashboard"))


def save(req):
    user = require_login(req)
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    for key, limit in FIELD_LIMITS.items():
        if key in req.form:
            data[key] = (req.form.get(key) or "").strip()[:limit]
    for key in ("event_dt", "akad_dt"):
        raw = (req.form.get(key + "_raw") or "").strip()
        if not raw:
            data[key] = ""
        elif core.parse_dt(raw):
            data[key] = core.parse_dt(raw).strftime("%Y-%m-%dT%H:%M")
        else:
            return back(f"/dashboard/i/{inv['id']}", err=f"Format tanggal {key} tidak valid.")
    banks = []
    for i in range(3):
        b = {
            "bank": (req.form.get(f"bank_{i}_name") or "").strip()[:40],
            "number": (req.form.get(f"bank_{i}_number") or "").strip()[:40],
            "holder": (req.form.get(f"bank_{i}_holder") or "").strip()[:60],
        }
        if b["number"]:
            banks.append(b)
    data["banks"] = banks
    ml = (req.form.get("maps_link") or "").strip()
    if ml and not ml.startswith(("http://", "https://")):
        return back(f"/dashboard/i/{inv['id']}", err="Link peta harus diawali http:// atau https://")
    req.conn.execute("UPDATE invitations SET data=?, updated_at=? WHERE id=?",
                     (db_json(data), db.now(), inv["id"]))
    req.conn.commit()
    db.audit(user["id"], "invitation_save", inv["slug"])
    return back(f"/dashboard/i/{inv['id']}", ok="Data undangan tersimpan.")


def db_json(obj):
    import json
    return json.dumps(obj, ensure_ascii=False)


def _reload(req, inv, data, msg, err=None):
    req.conn.execute("UPDATE invitations SET data=?, updated_at=? WHERE id=?",
                     (db_json(data), db.now(), inv["id"]))
    req.conn.commit()
    return back(f"/dashboard/i/{inv['id']}", ok=msg, err=err)


def cover_upload(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    f = core.first_file(req, "file")
    if not f:
        return back(f"/dashboard/i/{inv['id']}", err="Pilih file foto dulu.")
    try:
        name = core.save_upload(f, "image")
    except core.UploadError as e:
        return back(f"/dashboard/i/{inv['id']}", err=str(e))
    core.delete_upload(data.get("cover_file", ""))
    data["cover_file"] = name
    return _reload(req, inv, data, "Foto utama diganti.")


def gallery_upload(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    batch = req.files.get("file") or []
    if not batch:
        return back(f"/dashboard/i/{inv['id']}", err="Pilih file foto dulu.")
    gal = list(data.get("gallery") or [])
    if len(gal) + len(batch) > 12:
        return back(f"/dashboard/i/{inv['id']}", err="Maksimal 12 foto per undangan.")
    added = 0
    for f in batch:
        try:
            gal.append(core.save_upload(f, "image"))
            added += 1
        except core.UploadError as e:
            data["gallery"] = gal
            return _reload(req, inv, data, f"{added} foto ditambahkan.", err=str(e))
    data["gallery"] = gal
    return _reload(req, inv, data, f"{added} foto ditambahkan ke galeri.")


def gallery_delete(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    name = req.form.get("file") or ""
    gal = [f for f in (data.get("gallery") or []) if f != name]
    if name and core.MEDIA_RE.match(name):
        core.delete_upload(name)
    data["gallery"] = gal
    return _reload(req, inv, data, "Foto dihapus.")


def qris_upload(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    f = core.first_file(req, "file")
    if not f:
        return back(f"/dashboard/i/{inv['id']}", err="Pilih file gambar QRIS.")
    try:
        name = core.save_upload(f, "image")
    except core.UploadError as e:
        return back(f"/dashboard/i/{inv['id']}", err=str(e))
    core.delete_upload(data.get("qris_file", ""))
    data["qris_file"] = name
    return _reload(req, inv, data, "QRIS diperbarui.")


def music_save(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    mtype = req.form.get("music_type")
    if mtype not in ("none", "upload", "youtube"):
        return back(f"/dashboard/i/{inv['id']}", err="Pilihan musik tidak valid.")
    if mtype == "youtube":
        url = (req.form.get("music_youtube") or "").strip()[:300]
        vid = core.youtube_id(url)
        if not vid:
            return back(f"/dashboard/i/{inv['id']}", err="Link YouTube tidak dikenali. Tempel link video YouTube.")
        data["music_type"] = "youtube"
        data["music_youtube"] = url
        data["music_youtube_id"] = vid
    elif mtype == "upload":
        if not data.get("music_file"):
            return back(f"/dashboard/i/{inv['id']}", err="Unggah file audio dulu, baru pilih opsi ini.")
        data["music_type"] = "upload"
    else:
        data["music_type"] = "none"
    return _reload(req, inv, data, "Pengaturan musik disimpan.")


def music_upload(req):
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    f = core.first_file(req, "file")
    if not f:
        return back(f"/dashboard/i/{inv['id']}", err="Pilih file audio dulu.")
    try:
        name = core.save_upload(f, "audio")
    except core.UploadError as e:
        return back(f"/dashboard/i/{inv['id']}", err=str(e))
    core.delete_upload(data.get("music_file", ""))
    data["music_file"] = name
    data["music_type"] = "upload"
    return _reload(req, inv, data, "Audio terunggah dan dipakai di undangan.")


def activate(req):
    user = require_login(req)
    inv = own_invitation(req, req.params["id"])
    tpl = req.conn.execute("SELECT * FROM templates WHERE code=?", (inv["template_code"],)).fetchone()
    if tpl and tpl["is_premium"] and not core.premium_active(inv):
        settings = db.get_settings(req.conn)
        if plans.consume_quota(req.conn, user["id"], "Aktivasi undangan premium", inv["id"]):
            req.conn.execute(
                "UPDATE invitations SET premium_unlocked=1, premium_until=?, status='active', updated_at=? WHERE id=?",
                (core.premium_until_iso(settings), db.now(), inv["id"]))
            req.conn.commit()
            db.audit(user["id"], "invitation_activate_plan", inv["slug"])
            return back(f"/dashboard/i/{inv['id']}",
                        ok="Undangan aktif memakai 1 kuota paket akunmu.")
        return back("/dashboard/billing", err="Template premium butuh verifikasi pembayaran "
                                              "(per undangan atau paket akun) sebelum diaktifkan.")
    req.conn.execute("UPDATE invitations SET status='active', updated_at=? WHERE id=?",
                     (db.now(), inv["id"]))
    req.conn.commit()
    db.audit(user["id"], "invitation_activate", inv["slug"])
    return back(f"/dashboard/i/{inv['id']}", ok="Undangan aktif. Link siap disebar.")


def use_plan(req):
    """Aktifkan satu undangan terkunci memakai kuota paket akun."""
    user = require_login(req)
    inv = own_invitation(req, req.params["id"])
    if core.premium_active(inv):
        return back(f"/dashboard/i/{inv['id']}", ok="Undangan ini sudah aktif.")
    tpl = req.conn.execute("SELECT * FROM templates WHERE code=?", (inv["template_code"],)).fetchone()
    if not tpl or not tpl["is_premium"]:
        return back(f"/dashboard/i/{inv['id']}", err="Template ini bukan premium.")
    if not plans.consume_quota(req.conn, user["id"], "Aktivasi undangan premium", inv["id"]):
        return back("/dashboard/billing",
                    err="Kuota paket akunmu habis atau belum ada paket aktif. Beli paket dulu.")
    req.conn.execute(
        "UPDATE invitations SET premium_unlocked=1, premium_until=?, status='active', updated_at=? WHERE id=?",
        (core.premium_until_iso(db.get_settings(req.conn)), db.now(), inv["id"]))
    req.conn.commit()
    db.audit(user["id"], "invitation_use_plan", inv["slug"])
    return back(f"/dashboard/i/{inv['id']}", ok="Undangan aktif memakai 1 kuota paket akunmu.")


def delete(req):
    user = require_login(req)
    inv = own_invitation(req, req.params["id"])
    data = _data(inv)
    for f in (data.get("gallery") or []) + [data.get("cover_file", ""), data.get("qris_file", ""),
                                            data.get("music_file", "")]:
        core.delete_upload(f)
    req.conn.execute("DELETE FROM invitations WHERE id=?", (inv["id"],))
    req.conn.commit()
    db.audit(user["id"], "invitation_delete", inv["slug"])
    return back("/dashboard", ok="Undangan dihapus.")


# --------------------------------------------------------------------------
# tagihan / pembayaran
# --------------------------------------------------------------------------
def billing(req):
    user = require_login(req)
    settings = db.get_settings(req.conn)
    price = (settings.get("price_premium") or "").strip()
    pays = [dict(r) for r in req.conn.execute(
        "SELECT p.*, i.title ititle, i.slug islug FROM payments p "
        "LEFT JOIN invitations i ON i.id=p.invitation_id "
        "WHERE p.user_id=? ORDER BY p.id DESC", (user["id"],))]
    locked = [dict(r) for r in req.conn.execute(
        "SELECT i.*, t.is_premium FROM invitations i JOIN templates t ON t.code=i.template_code "
        "WHERE i.user_id=? AND t.is_premium=1", (user["id"],))]
    # premium_unlocked=1 tapi premium_until lewat juga masuk daftar (bisa diperpanjang)
    locked = [r for r in locked if not core.premium_active(r)]
    reseller = _my_reseller(req.conn, user)
    my_plan = plans.plan_status(req.conn, user["id"])

    plan_cards = []
    for p in plans.list_plans(req.conn, only_active=True):
        harga = core.rupiah(p["price"]) if p["price"] > 0 else "belum diatur"
        lama = f'{p["duration_days"]} hari' if p["duration_days"] else "tanpa masa aktif"
        kuota = f'{p["quota_invitations"]} undangan premium' if p["quota_invitations"] else "kuota belum diatur"
        if p["price"] > 0:
            beli = f"""
  <form method="post" action="/dashboard/billing/plan" enctype="multipart/form-data" class="stack tight">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input type="hidden" name="plan_id" value="{p['id']}">
    <label>Bukti transfer (JPG/PNG/PDF)<input type="file" name="proof" accept="image/*,application/pdf" required></label>
    <label>Catatan (opsional)<input name="note" maxlength="200" placeholder="Transfer dari BCA a.n. ..."></label>
    <button class="btn tiny" type="submit">Beli paket ini</button>
  </form>"""
        else:
            beli = '<p class="muted small">Harga belum diatur admin — paket ini belum bisa dibeli.</p>'
        plan_cards.append(f"""<article class="card tight">
  <div class="inv-h"><b>{core.esc(p['name'])}</b><span class="chip">{core.esc(harga)}</span></div>
  <p class="muted small">Masa aktif: {core.esc(lama)} · Kuota: {core.esc(kuota)}</p>
  {beli}
</article>""")

    plan_status_html = ""
    if my_plan:
        plan_status_html = f"""
<div class="card"><h3>Paket akun aktif</h3>
  <p><b>{core.esc(', '.join(my_plan['names']) or 'Paket akun')}</b> · sisa kuota
  <b>{my_plan['quota_left']}</b> undangan premium · berlaku sampai
  {core.esc(my_plan['expires_at'][:10])}</p>
  <p class="muted small">Kuota terpakai saat kamu membuat atau mengaktifkan undangan
  bertemplate premium. Kuota tidak kembali kalau undangan dihapus.</p></div>"""
    opts = "".join(f'<option value="{r["id"]}">{core.esc(r["title"])}</option>' for r in locked)
    rows = "".join(f"""<tr><td>{core.esc(p['created_at'][:10])}</td>
      <td>{core.esc('Topup kredit' if p['kind'] == 'reseller_topup' else ('Paket akun' if p['kind'] == 'plan' else (p['ititle'] or 'Premium')))}</td>
      <td>{core.rupiah(p['amount'])}</td>
      <td><span class="chip {'ok' if p['status'] == 'approved' else ('err' if p['status'] == 'rejected' else 'warn')}">{core.esc(p['status'])}</span>
        {'<br><span class="muted small">' + core.esc(p['admin_note']) + '</span>' if p['admin_note'] else ''}</td></tr>"""
                  for p in pays)

    reseller_block = ""
    if reseller:
        per = (settings.get("price_reseller_credit") or "").strip()
        reseller_block = f"""
<div class="card"><h3>Saldo kredit reseller</h3>
  <p><b>{reseller['credit_balance']} kredit</b> · harga per kredit
  {core.rupiah(per) if per.isdigit() else 'belum diatur admin'}</p>
  <a class="btn tiny ghost" href="/reseller">Kelola reseller</a></div>"""

    if price.isdigit():
        pay_card = f"""
  <form method="post" action="/dashboard/billing/pay" enctype="multipart/form-data" class="stack">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <label>Untuk undangan (kalau premium){'<select name="invitation_id" required>' + opts + '</select>' if locked else '<select name="invitation_id"><option value="">— tidak terkait undangan —</option></select>'}</label>
    <label>Nominal yang ditransfer (angka, tanpa titik)<input name="amount" inputmode="numeric" required placeholder="tanpa Rp, tanpa titik"></label>
    <label>Catatan (opsional)<input name="note" maxlength="200" placeholder="Transfer dari BCA a.n. ..."></label>
    <label>Bukti transfer (JPG/PNG/PDF, maks 8 MB)<input type="file" name="proof" accept="image/*,application/pdf" required></label>
    <button class="btn" type="submit">Kirim bukti</button>
  </form>
  <p class="muted small">Admin memverifikasi manual. Template premium terbuka
  {core.premium_months(settings)} bulan setelah disetujui.</p>"""
    else:
        # Harga kosong = jangan biarkan user transfer nominal karangan.
        pay_card = """
  <p class="muted small">Harga premium belum diatur admin, jadi pembayaran per undangan
  belum bisa dilakukan. <b>Hubungi admin</b> untuk informasi harga.</p>
  <button class="btn" type="button" disabled>Bayar per undangan (belum aktif)</button>"""

    body = f"""
{core.flash_from_query(req.query)}
<h1>Tagihan &amp; Pembayaran</h1>
<div class="card">
  <h3>Harga premium</h3>
  <p>{'Paket premium ' + core.rupiah(price) + ' per undangan.' if price.isdigit() else 'Harga premium belum diatur admin. Hubungi admin untuk nominal transfer.'}</p>
  <p class="muted small">Masa aktif premium: {core.premium_months(settings)} bulan sejak pembayaran diverifikasi (diatur admin).</p>
  <p class="muted small">Rekening tujuan: {core.esc(settings.get('bank_name') or '-')} {core.esc(settings.get('bank_account') or '-')} a.n. {core.esc(settings.get('bank_holder') or '-')}</p>
  <p class="muted small">{core.esc(settings.get('qris_note') or '')}</p>
</div>
<div class="card">
  <h3>Paket akun (banyak undangan)</h3>
  <p class="muted small">Selain bayar per undangan, kamu bisa beli paket akun: kuota beberapa
  undangan premium sekaligus plus masa aktif. Harga diatur admin.</p>
  <div class="grid2">{''.join(plan_cards) or '<p class="muted small">Belum ada paket akun yang dibuka admin.</p>'}</div>
</div>
{plan_status_html}
{reseller_block}
<div class="card">
  <h3>Unggah bukti transfer</h3>
  {pay_card}
</div>
<div class="card">
  <h3>Riwayat pembayaran</h3>
  <table class="tbl"><thead><tr><th>Tanggal</th><th>Untuk</th><th>Nominal</th><th>Status</th></tr></thead>
  <tbody>{rows or '<tr><td colspan="4" class="muted">Belum ada pembayaran.</td></tr>'}</tbody></table>
</div>"""
    return html(core.layout_page("Tagihan", body, user, active="/dashboard/billing"))


def pay_post(req):
    user = require_login(req)
    settings = db.get_settings(req.conn)
    if not (settings.get("price_premium") or "").strip().isdigit():
        return back("/dashboard/billing",
                    err="Harga premium belum diatur admin. Hubungi admin sebelum transfer.")
    amount = core.to_int(req.form.get("amount"), 0, 0)
    if amount <= 0:
        return back("/dashboard/billing", err="Nominal harus angka lebih dari 0.")
    f = core.first_file(req, "proof")
    if not f:
        return back("/dashboard/billing", err="Unggah bukti transfer dulu.")
    inv_id = (req.form.get("invitation_id") or "").strip()
    inv = None
    if inv_id:
        inv = own_invitation(req, inv_id)
    try:
        proof = core.save_upload(f, "proof")
    except core.UploadError as e:
        return back("/dashboard/billing", err=str(e))
    req.conn.execute(
        "INSERT INTO payments(user_id,kind,invitation_id,reseller_id,amount,method,proof_file,note,"
        "status,created_at) VALUES(?,?,?,?,?,'transfer',?,?,'pending',?)",
        (user["id"], "invitation", inv["id"] if inv else None, None, amount, proof,
         (req.form.get("note") or "").strip()[:200], db.now()))
    if inv:
        req.conn.execute("UPDATE invitations SET status='pending_payment', updated_at=? WHERE id=?",
                         (db.now(), inv["id"]))
    req.conn.commit()
    db.audit(user["id"], "payment_submit", f"amount={amount}")
    return back("/dashboard/billing", ok="Bukti terkirim. Menunggu verifikasi admin.")


def buy_plan(req):
    """Beli paket akun: nominal diambil dari harga paket di DB, bukan dari form."""
    user = require_login(req)
    plan_id = core.to_int(req.form.get("plan_id"), 0)
    plan = plans.get_plan(req.conn, plan_id)
    if not plan or not plan["is_active"]:
        return back("/dashboard/billing", err="Paket tidak ditemukan atau sudah ditutup.")
    if plan["price"] <= 0:
        return back("/dashboard/billing",
                    err="Harga paket ini belum diatur admin. Belum bisa dibeli.")
    f = core.first_file(req, "proof")
    if not f:
        return back("/dashboard/billing", err="Unggah bukti transfer dulu.")
    try:
        proof = core.save_upload(f, "proof")
    except core.UploadError as e:
        return back("/dashboard/billing", err=str(e))
    req.conn.execute(
        "INSERT INTO payments(user_id,kind,plan_id,amount,method,proof_file,note,status,created_at) "
        "VALUES(?,'plan',?,?,'transfer',?,?,'pending',?)",
        (user["id"], plan["id"], plan["price"], proof,
         (req.form.get("note") or "").strip()[:200], db.now()))
    req.conn.commit()
    db.audit(user["id"], "plan_payment_submit", f"plan={plan['id']} amount={plan['price']}")
    return back("/dashboard/billing",
                ok=f"Bukti pembelian paket '{plan['name']}' terkirim. Menunggu verifikasi admin.")