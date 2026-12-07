"""Dashboard admin: verifikasi bayar, pengguna, undangan, template, harga, reseller."""
from . import core, db, invite, plans, web
from .web import Abort, html, redirect, back


def require_admin(req):
    if not req.user:
        raise Abort("Silakan masuk dulu.", 401)
    if req.user["role"] != "admin":
        raise Abort("Halaman ini khusus admin.", 403)
    return req.user


def _num(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return row[0] if row else 0


def summary(req):
    user = require_admin(req)
    c = req.conn
    stats = [
        ("Undangan aktif", _num(c, "SELECT COUNT(*) FROM invitations WHERE status='active'")),
        ("Total undangan", _num(c, "SELECT COUNT(*) FROM invitations")),
        ("Pengguna", _num(c, "SELECT COUNT(*) FROM users WHERE role!='admin'")),
        ("Reseller", _num(c, "SELECT COUNT(*) FROM resellers")),
        ("Bayar menunggu", _num(c, "SELECT COUNT(*) FROM payments WHERE status='pending'")),
        ("Paket akun aktif", _num(c, "SELECT COUNT(*) FROM subscriptions WHERE expires_at > ?", (db.now(),))),
        ("Pendapatan terverifikasi",
         core.rupiah(_num(c, "SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='approved'"))),
        ("RSVP masuk", _num(c, "SELECT COUNT(*) FROM rsvp")),
        ("Template aktif", _num(c, "SELECT COUNT(*) FROM templates WHERE is_active=1")),
    ]
    cards = "".join(f'<div class="stat"><span>{core.esc(k)}</span><b>{core.esc(v)}</b></div>'
                    for k, v in stats)
    pending = [dict(r) for r in c.execute(
        "SELECT p.*, u.email uemail, i.title ititle FROM payments p JOIN users u ON u.id=p.user_id "
        "LEFT JOIN invitations i ON i.id=p.invitation_id WHERE p.status='pending' "
        "ORDER BY p.id ASC LIMIT 10")]
    rows = "".join(f"""<tr><td>{core.esc(p['created_at'][:16].replace('T',' '))}</td>
      <td>{core.esc(p['uemail'])}</td><td>{core.esc(p['ititle'] or '—')}</td>
      <td>{core.rupiah(p['amount'])}</td>
      <td><a class="btn tiny" href="/admin/payments">Periksa</a></td></tr>""" for p in pending)
    body = f"""
{core.flash_from_query(req.query)}
<h1>Ringkasan</h1>
<div class="stats">{cards}</div>
<div class="card"><h3>Antrean verifikasi</h3>
<table class="tbl"><thead><tr><th>Waktu</th><th>Pengguna</th><th>Undangan</th><th>Nominal</th><th></th></tr></thead>
<tbody>{rows or '<tr><td colspan="5" class="muted">Tidak ada pembayaran menunggu.</td></tr>'}</tbody></table>
<a class="btn tiny ghost" href="/admin/payments?status=pending">Buka antrean lengkap</a></div>"""
    return html(core.layout_page("Ringkasan admin", body, user, active="/admin"))


PAY_KIND = {"invitation": "Aktivasi premium (per undangan)",
            "reseller_topup": "Topup kredit reseller",
            "plan": "Paket akun (banyak undangan)"}


def payments(req):
    user = require_admin(req)
    status = req.query.get("status", "pending")
    if status not in ("pending", "approved", "rejected", "all"):
        status = "pending"
    sql = ("SELECT p.*, u.email uemail, u.name uname, i.title ititle, i.slug islug, "
           "r.brand_name rbrand, pl.name plname FROM payments p JOIN users u ON u.id=p.user_id "
           "LEFT JOIN invitations i ON i.id=p.invitation_id "
           "LEFT JOIN resellers r ON r.id=p.reseller_id "
           "LEFT JOIN plans pl ON pl.id=p.plan_id ")
    args = ()
    if status != "all":
        sql += "WHERE p.status=? "
        args = (status,)
    rows = [dict(r) for r in req.conn.execute(sql + "ORDER BY p.id DESC LIMIT 200", args)]

    items = []
    for p in rows:
        proof = ""
        if p["proof_file"] and core.MEDIA_RE.match(p["proof_file"]):
            proof = (f'<a href="/media/{core.esc(p["proof_file"])}" target="_blank" rel="noopener">'
                     f'bukti transfer</a>')
        actions = ""
        if p["status"] == "pending":
            actions = f"""
  <form method="post" action="/admin/payments/{p['id']}/review" class="stack tight">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input name="note" maxlength="200" placeholder="Catatan admin (opsional)">
    <div class="row">
      <button class="btn tiny" name="decision" value="approve" type="submit">Setujui</button>
      <button class="btn tiny danger" name="decision" value="reject" type="submit">Tolak</button>
    </div>
  </form>"""
        items.append(f"""<article class="card tight">
  <div class="inv-h"><b>{core.esc(PAY_KIND.get(p['kind'], p['kind']))}</b>
    <span class="chip {'ok' if p['status'] == 'approved' else ('err' if p['status'] == 'rejected' else 'warn')}">{core.esc(p['status'])}</span></div>
  <p class="muted small">{core.esc(p['created_at'][:16].replace('T', ' '))} ·
    {core.esc(p['uname'])} ({core.esc(p['uemail'])})</p>
  <p>Nominal: <b>{core.rupiah(p['amount'])}</b>
    {'· kredit: ' + str(p['credits']) if p['credits'] else ''}</p>
  <p class="muted small">Undangan: {core.esc(p['ititle'] or '—')}
    {'(<code>/u/' + core.esc(p['islug']) + '</code>)' if p['islug'] else ''}
    {'· paket: ' + core.esc(p['plname'] or '(paket dihapus)') if p['kind'] == 'plan' else ''}
    {'· brand reseller: ' + core.esc(p['rbrand'] or '') if p['kind'] == 'reseller_topup' else ''}</p>
  <p>Bukti: {proof or '<span class="muted">tidak ada</span>'}
    {('· catatan user: ' + core.esc(p['note'])) if p['note'] else ''}</p>
  {('<p class="muted small">Catatan admin: ' + core.esc(p['admin_note']) + '</p>') if p['admin_note'] else ''}
  {actions}
</article>""")

    tabs = "".join(f'<a class="btn tiny {"ghost" if status != s else ""}" href="/admin/payments?status={s}">{label}</a>'
                   for s, label in [("pending", "Menunggu"), ("approved", "Disetujui"),
                                    ("rejected", "Ditolak"), ("all", "Semua")])
    body = f"""
{core.flash_from_query(req.query)}
<h1>Verifikasi pembayaran</h1>
<p class="row">{tabs}</p>
{''.join(items) or '<div class="card"><p class="muted">Tidak ada data pada filter ini.</p></div>'}"""
    return html(core.layout_page("Verifikasi pembayaran", body, user, active="/admin/payments"))


def payment_review(req):
    user = require_admin(req)
    pid = int(req.params["id"])
    decision = req.form.get("decision")
    note = (req.form.get("note") or "").strip()[:200]
    if decision not in ("approve", "reject"):
        return back("/admin/payments", err="Keputusan tidak dikenal.")
    p = req.conn.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
    if not p:
        return back("/admin/payments", err="Pembayaran tidak ada.")
    if p["status"] != "pending":
        return back("/admin/payments", err="Pembayaran ini sudah diproses sebelumnya.")
    if decision == "approve":
        req.conn.execute(
            "UPDATE payments SET status='approved', admin_note=?, reviewed_at=?, reviewed_by=? WHERE id=?",
            (note, db.now(), user["id"], pid))
        if p["kind"] == "invitation" and p["invitation_id"]:
            settings = db.get_settings(req.conn)
            req.conn.execute(
                "UPDATE invitations SET premium_unlocked=1, premium_until=?, status='active', updated_at=? WHERE id=?",
                (core.premium_until_iso(settings), db.now(), p["invitation_id"]))
            note_until = f"premium aktif {core.premium_months(settings)} bulan"
            note = (note + " · " + note_until).strip(" ·")[:200]
            req.conn.execute("UPDATE payments SET admin_note=? WHERE id=?", (note, pid))
        elif p["kind"] == "plan" and p["plan_id"]:
            plan = plans.get_plan(req.conn, p["plan_id"])
            if plan:
                exp = plans.grant(req.conn, p["user_id"], plan, pid)
                note_plan = f"paket {plan['name']} aktif sampai {exp.strftime('%Y-%m-%d')}"
                note = (note + " · " + note_plan).strip(" ·")[:200]
                req.conn.execute("UPDATE payments SET admin_note=? WHERE id=?", (note, pid))
        elif p["kind"] == "reseller_topup":
            rid = p["reseller_id"]
            if not rid:
                r = req.conn.execute("SELECT id FROM resellers WHERE user_id=?", (p["user_id"],)).fetchone()
                rid = r["id"] if r else None
            if rid:
                credits = p["credits"] or 0
                req.conn.execute("UPDATE resellers SET credit_balance=credit_balance+? WHERE id=?",
                                 (credits, rid))
                req.conn.execute(
                    "INSERT INTO credit_ledger(reseller_id,delta,reason,payment_id,created_at) "
                    "VALUES(?,?,?,?,?)", (rid, credits, "Topup disetujui", pid, db.now()))
        msg = "Pembayaran disetujui."
    else:
        req.conn.execute(
            "UPDATE payments SET status='rejected', admin_note=?, reviewed_at=?, reviewed_by=? WHERE id=?",
            (note, db.now(), user["id"], pid))
        if p["kind"] == "invitation" and p["invitation_id"]:
            req.conn.execute(
                "UPDATE invitations SET status='draft', updated_at=? WHERE id=? "
                "AND premium_unlocked=0", (db.now(), p["invitation_id"]))
        msg = "Pembayaran ditolak."
    req.conn.commit()
    db.audit(user["id"], "payment_" + decision, f"payment={pid} note={note}")
    return back("/admin/payments", ok=msg)


def users(req):
    user = require_admin(req)
    rows = [dict(r) for r in req.conn.execute(
        "SELECT u.*, (SELECT COUNT(*) FROM invitations i WHERE i.user_id=u.id) ninv, "
        "r.id rid, r.brand_name rbrand, r.credit_balance rbal "
        "FROM users u LEFT JOIN resellers r ON r.user_id=u.id ORDER BY u.id DESC")]
    items = "".join(f"""<tr>
  <td>{core.esc(r['name'])}<br><span class="muted small">{core.esc(r['email'])}</span></td>
  <td>{core.esc(r['role'])}</td><td>{r['ninv']}</td>
  <td>{core.esc(r['rbrand'] or '—')}</td>
  <td>{r['rbal'] if r['rid'] is not None else '—'}</td>
  <td>{'aktif' if r['is_active'] else 'nonaktif'}</td>
  <td>
    <form method="post" action="/admin/users/{r['id']}/toggle" class="inline">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <button class="btn tiny ghost" type="submit">{'Nonaktifkan' if r['is_active'] else 'Aktifkan'}</button>
    </form>
    {'' if r['role'] == 'reseller' else f'''<form method="post" action="/admin/users/{r['id']}/reseller" class="inline tight">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <input name="brand_name" placeholder="Nama brand reseller" maxlength="60" required>
      <button class="btn tiny" type="submit">Jadikan reseller</button></form>'''}
  </td></tr>""" for r in rows)
    body = f"""
{core.flash_from_query(req.query)}
<h1>Pengguna</h1>
<div class="card">
<table class="tbl"><thead><tr><th>Nama</th><th>Peran</th><th>Undangan</th><th>Brand</th><th>Kredit</th><th>Status</th><th>Aksi</th></tr></thead>
<tbody>{items}</tbody></table></div>"""
    return html(core.layout_page("Pengguna", body, user, active="/admin/users"))


def user_toggle(req):
    user = require_admin(req)
    uid = int(req.params["id"])
    if uid == user["id"]:
        return back("/admin/users", err="Tidak bisa menonaktifkan akun sendiri.")
    row = req.conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return back("/admin/users", err="Pengguna tidak ada.")
    req.conn.execute("UPDATE users SET is_active=? WHERE id=?", (0 if row["is_active"] else 1, uid))
    req.conn.commit()
    db.audit(user["id"], "user_toggle", f"user={uid}")
    return back("/admin/users", ok="Status pengguna diubah.")


def user_make_reseller(req):
    user = require_admin(req)
    uid = int(req.params["id"])
    brand = (req.form.get("brand_name") or "").strip()[:60]
    if len(brand) < 2:
        return back("/admin/users", err="Nama brand minimal 2 karakter.")
    row = req.conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return back("/admin/users", err="Pengguna tidak ada.")
    req.conn.execute("UPDATE users SET role='reseller' WHERE id=?", (uid,))
    req.conn.execute(
        "INSERT INTO resellers(user_id,brand_name,brand_color,credit_balance,created_at) "
        "VALUES(?,?,?,0,?) ON CONFLICT(user_id) DO UPDATE SET brand_name=excluded.brand_name",
        (uid, brand, "#8a6d3b", db.now()))
    req.conn.commit()
    db.audit(user["id"], "make_reseller", f"user={uid} brand={brand}")
    return back("/admin/users", ok="Pengguna dijadikan reseller dengan brand sendiri.")


def invitations(req):
    user = require_admin(req)
    rows = [dict(r) for r in req.conn.execute(
        "SELECT i.*, u.email uemail, t.is_premium, t.name tname FROM invitations i "
        "JOIN users u ON u.id=i.user_id LEFT JOIN templates t ON t.code=i.template_code "
        "ORDER BY i.id DESC LIMIT 300")]
    items = "".join(f"""<tr>
  <td><b>{core.esc(r['title'])}</b><br><span class="muted small"><code>/u/{core.esc(r['slug'])}</code></span></td>
  <td>{core.esc(r['uemail'])}</td><td>{core.esc(r['tname'] or r['template_code'])}</td>
  <td>{core.esc(r['status'])}{'<br><span class="muted small">premium aktif</span>' if core.premium_active(r) else ('<br><span class="muted small">premium kedaluwarsa</span>' if r['premium_unlocked'] else '')}</td>
  <td>{r['views']}</td>
  <td>
    <form method="post" action="/admin/invitations/{r['id']}/status" class="inline">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <select name="status">
        {''.join(f'<option value="{s}" {"selected" if r["status"] == s else ""}>{s}</option>' for s in ("draft", "pending_payment", "active", "suspended"))}
      </select>
      <button class="btn tiny ghost" type="submit">Ubah</button>
    </form>
  </td></tr>""" for r in rows)
    body = f"""
{core.flash_from_query(req.query)}
<h1>Semua undangan</h1>
<div class="card"><table class="tbl"><thead><tr><th>Undangan</th><th>Pemilik</th><th>Template</th><th>Status</th><th>Dilihat</th><th>Aksi</th></tr></thead>
<tbody>{items or '<tr><td colspan="6" class="muted">Belum ada undangan.</td></tr>'}</tbody></table></div>"""
    return html(core.layout_page("Undangan", body, user, active="/admin/invitations"))


def invitation_status(req):
    user = require_admin(req)
    iid = int(req.params["id"])
    status = req.form.get("status")
    if status not in ("draft", "pending_payment", "active", "suspended"):
        return back("/admin/invitations", err="Status tidak valid.")
    req.conn.execute("UPDATE invitations SET status=?, updated_at=? WHERE id=?", (status, db.now(), iid))
    req.conn.commit()
    db.audit(user["id"], "invitation_status", f"{iid} -> {status}")
    return back("/admin/invitations", ok="Status undangan diubah.")


def templates(req):
    user = require_admin(req)
    rows = [dict(r) for r in req.conn.execute(
        "SELECT * FROM templates ORDER BY is_premium, sort, name")]
    items = "".join(f"""<tr>
  <td><b>{core.esc(r['name'])}</b><br><span class="muted small">{core.esc(r['code'])}</span></td>
  <td>{core.esc(r['category'])}</td>
  <td>{'premium' if r['is_premium'] else 'gratis'}</td>
  <td>{'aktif' if r['is_active'] else 'nonaktif'}</td>
  <td>{core.esc(r['source'])}</td>
  <td class="row">
    <form method="post" action="/admin/templates/{core.esc(r['code'])}/toggle" class="inline">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <input type="hidden" name="field" value="is_active">
      <button class="btn tiny ghost" type="submit">{'Nonaktifkan' if r['is_active'] else 'Aktifkan'}</button>
    </form>
    <form method="post" action="/admin/templates/{core.esc(r['code'])}/toggle" class="inline">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <input type="hidden" name="field" value="is_premium">
      <button class="btn tiny ghost" type="submit">{'Jadikan gratis' if r['is_premium'] else 'Jadikan premium'}</button>
    </form>
  </td></tr>""" for r in rows)
    body = f"""
{core.flash_from_query(req.query)}
<h1>Template</h1>
<p class="muted small">Template dibaca dari folder <code>templates/</code> (desain oleh Sinta).
Tekan sinkron setelah menambah folder baru.</p>
<form method="post" action="/admin/templates/sync" class="inline">
  <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
  <button class="btn tiny" type="submit">Sinkron dari folder</button>
</form>
<div class="card"><table class="tbl"><thead><tr><th>Template</th><th>Kategori</th><th>Paket</th><th>Status</th><th>Sumber</th><th>Aksi</th></tr></thead>
<tbody>{items or '<tr><td colspan="6" class="muted">Belum ada template.</td></tr>'}</tbody></table></div>"""
    return html(core.layout_page("Template", body, user, active="/admin/templates"))


def template_toggle(req):
    user = require_admin(req)
    code = req.params["code"]
    field = req.form.get("field")
    if field not in ("is_active", "is_premium"):
        return back("/admin/templates", err="Kolom tidak dikenal.")
    row = req.conn.execute("SELECT * FROM templates WHERE code=?", (code,)).fetchone()
    if not row:
        return back("/admin/templates", err="Template tidak ada.")
    newval = 0 if row[field] else 1
    req.conn.execute(f"UPDATE templates SET {field}=? WHERE code=?", (newval, code))
    req.conn.commit()
    db.audit(user["id"], "template_toggle", f"{code}.{field}={newval}")
    return back("/admin/templates", ok="Template diperbarui.")


def template_sync(req):
    user = require_admin(req)
    found = invite.sync_templates(req.conn)
    db.audit(user["id"], "template_sync", f"{len(found)} template")
    return back("/admin/templates", ok=f"{len(found)} template tersinkron dari folder.")


SETTING_FIELDS = [
    ("price_premium", "Harga paket premium (angka, Rp)"),
    ("price_reseller_credit", "Harga per kredit reseller (angka, Rp)"),
    ("premium_duration_months", "Masa aktif premium per undangan (bulan, default 12)"),
    ("credits_per_premium", "Kredit yang dipotong per template premium"),
    ("plan_free_max_invitations", "Batas undangan paket gratis (kosong = tanpa batas)"),
    ("bank_name", "Nama bank tujuan transfer"),
    ("bank_account", "Nomor rekening tujuan"),
    ("bank_holder", "Atas nama rekening"),
    ("qris_note", "Catatan QRIS pembayaran"),
    ("contact_wa", "Nomor WhatsApp admin (opsional)"),
    ("brand_name", "Nama brand platform"),
    ("site_tagline", "Tagline halaman depan"),
    ("site_url", "URL situs (isi setelah domain dipilih, mis. https://namadomain.id)"),
]


NUMERIC_SETTINGS = {"price_premium", "price_reseller_credit", "credits_per_premium",
                    "plan_free_max_invitations", "premium_duration_months"}


def settings(req):
    user = require_admin(req)
    s = db.get_settings(req.conn)
    fields = ""
    for key, label in SETTING_FIELDS:
        val = s.get(key, "")
        if key in NUMERIC_SETTINGS:
            fields += (f'<label>{core.esc(label)}'
                       f'<input name="{key}" value="{core.esc(val)}" inputmode="numeric" '
                       f'placeholder="belum diatur"></label>')
        elif key == "site_tagline":
            fields += f'<label>{core.esc(label)}<input name="{key}" maxlength="140" value="{core.esc(val)}"></label>'
        else:
            fields += f'<label>{core.esc(label)}<input name="{key}" maxlength="120" value="{core.esc(val)}"></label>'
    missing = [label for key, label in SETTING_FIELDS[:2] if not (s.get(key) or "").strip()]
    warn = ""
    if missing:
        warn = ('<div class="alert warn">Belum ditetapkan: ' + core.esc(", ".join(missing)) +
                '. Harga Final menunggu keputusan Pak Aliv — jangan diisi angka asal.</div>')
    body = f"""
{core.flash_from_query(req.query)}
<h1>Harga &amp; setting</h1>
{warn}
<form method="post" action="/admin/settings" class="stack card">{fields}
  <button class="btn" type="submit">Simpan setting</button>
</form>
<div class="card"><h3>Backup database</h3>
<p class="muted small">Backup harian otomatis saat server dijalankan. Bisa juga manual:</p>
<form method="post" action="/admin/backup" class="inline">
  <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
  <button class="btn tiny ghost" type="submit">Backup sekarang</button>
</form></div>"""
    return html(core.layout_page("Harga & setting", body, user, active="/admin/settings"))


def settings_save(req):
    user = require_admin(req)
    for key, _label in SETTING_FIELDS:
        if key in req.form:
            val = (req.form.get(key) or "").strip()[:200]
            if key in NUMERIC_SETTINGS and val:
                if not val.isdigit():
                    return back("/admin/settings", err=f"Nilai {key} harus angka.")
            if key == "premium_duration_months":
                if not val or not val.isdigit() or not (1 <= int(val) <= 120):
                    return back("/admin/settings",
                                err="Masa aktif premium harus 1-120 bulan (default 12).")
            if key == "site_url" and val and not core.site_base({"site_url": val}):
                return back("/admin/settings",
                            err="URL situs harus diawali http:// atau https:// dan tanpa spasi.")
            db.set_setting(key, val, req.conn)
    db.audit(user["id"], "settings_save", "")
    return back("/admin/settings", ok="Setting disimpan.")


def _plan_form(p=None, csrf=""):
    p = p or {}
    return f"""
  <input type="hidden" name="_csrf" value="{core.esc(csrf)}">
  <label>Nama paket<input name="name" maxlength="60" required value="{core.esc(p.get('name', ''))}"
    placeholder="Contoh: Paket Hemat 5 Undangan"></label>
  <div class="two">
    <label>Harga (angka Rp, kosong = belum diatur)
      <input name="price" inputmode="numeric" value="{p.get('price') or ''}" placeholder="belum diatur"></label>
    <label>Masa aktif (hari, 0 = tanpa batas)
      <input name="duration_days" inputmode="numeric" value="{p.get('duration_days', '')}" placeholder="365"></label>
    <label>Kuota undangan premium
      <input name="quota_invitations" inputmode="numeric" value="{p.get('quota_invitations', '')}" placeholder="5"></label>
    <label>Urutan tampil<input name="sort" inputmode="numeric" value="{p.get('sort', 100)}"></label>
  </div>"""


def admin_plans(req):
    user = require_admin(req)
    rows = plans.list_plans(req.conn)
    counts = {r["plan_id"]: r["n"] for r in req.conn.execute(
        "SELECT plan_id, COUNT(*) n FROM subscriptions WHERE expires_at > ? GROUP BY plan_id",
        (db.now(),))}
    cards = []
    for p in rows:
        harga = core.rupiah(p["price"]) if p["price"] > 0 else "belum diatur"
        cards.append(f"""<article class="card">
  <div class="inv-h"><b>{core.esc(p['name'])}</b>
    <span class="chip {'ok' if p['is_active'] else ''}">{'aktif' if p['is_active'] else 'nonaktif'}</span></div>
  <p class="muted small">Harga: <b>{core.esc(harga)}</b> · masa aktif {p['duration_days']} hari
    · kuota {p['quota_invitations']} · {counts.get(p['id'], 0)} langganan aktif
    · kode <code>{core.esc(p['code'])}</code></p>
  <form method="post" action="/admin/plans/{p['id']}/save" class="stack tight">{_plan_form(p, req.csrf)}
    <button class="btn tiny" type="submit">Simpan perubahan</button>
  </form>
  <div class="row">
    <form method="post" action="/admin/plans/{p['id']}/toggle" class="inline">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <button class="btn tiny ghost" type="submit">{'Nonaktifkan' if p['is_active'] else 'Aktifkan'}</button>
    </form>
    <form method="post" action="/admin/plans/{p['id']}/delete" class="inline"
      onsubmit="return confirm('Hapus paket ini? Langganan yang sudah ada tetap jalan.')">
      <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
      <button class="btn tiny danger" type="submit">Hapus paket</button>
    </form>
  </div>
</article>""")
    body = f"""
{core.flash_from_query(req.query)}
<h1>Paket akun</h1>
<p class="muted small">Model jual kedua: satu paket berisi kuota beberapa undangan premium +
masa aktif. Harga dan kuota diisi di sini — tidak ditanam di kode. Kosongkan harga
kalau belum diputuskan; paket akan tampil &quot;belum diatur&quot; dan tidak bisa dibeli.</p>
<div class="card"><h3>Buat paket baru</h3>
<form method="post" action="/admin/plans/new" class="stack">{_plan_form(None, req.csrf)}
  <button class="btn" type="submit">Tambah paket</button>
</form></div>
{''.join(cards) or '<div class="card"><p class="muted">Belum ada paket akun.</p></div>'}"""
    return html(core.layout_page("Paket akun", body, user, active="/admin/plans"))


def _plan_input(req):
    name = (req.form.get("name") or "").strip()[:60]
    if len(name) < 3:
        return None, "Nama paket minimal 3 karakter."
    price_raw = (req.form.get("price") or "").strip()
    if price_raw and not price_raw.isdigit():
        return None, "Harga harus angka (atau kosongkan kalau belum diatur)."
    values = {
        "name": name,
        "price": int(price_raw or 0),
        "duration_days": core.to_int(req.form.get("duration_days"), 0, 0, 3650),
        "quota_invitations": core.to_int(req.form.get("quota_invitations"), 0, 0, 1000),
        "sort": core.to_int(req.form.get("sort"), 100, 0, 9999),
    }
    return values, ""


def plan_new(req):
    user = require_admin(req)
    values, err = _plan_input(req)
    if err:
        return back("/admin/plans", err=err)
    base = core.slugify(values["name"])[:48] or "paket"
    code, n = base, 1
    while req.conn.execute("SELECT 1 FROM plans WHERE code=?", (code,)).fetchone():
        n += 1
        code = f"{base}-{n}"
    req.conn.execute(
        "INSERT INTO plans(code,name,price,duration_days,quota_invitations,is_active,sort,created_at) "
        "VALUES(?,?,?,?,?,1,?,?)",
        (code, values["name"], values["price"], values["duration_days"],
         values["quota_invitations"], values["sort"], db.now()))
    req.conn.commit()
    db.audit(user["id"], "plan_create", code)
    return back("/admin/plans", ok="Paket akun dibuat.")


def plan_save(req):
    user = require_admin(req)
    plan = plans.get_plan(req.conn, core.to_int(req.params["id"], 0))
    if not plan:
        return back("/admin/plans", err="Paket tidak ada.")
    values, err = _plan_input(req)
    if err:
        return back("/admin/plans", err=err)
    req.conn.execute(
        "UPDATE plans SET name=?,price=?,duration_days=?,quota_invitations=?,sort=? WHERE id=?",
        (values["name"], values["price"], values["duration_days"],
         values["quota_invitations"], values["sort"], plan["id"]))
    req.conn.commit()
    db.audit(user["id"], "plan_save", f"plan={plan['id']}")
    return back("/admin/plans", ok="Paket diperbarui.")


def plan_toggle(req):
    user = require_admin(req)
    plan = plans.get_plan(req.conn, core.to_int(req.params["id"], 0))
    if not plan:
        return back("/admin/plans", err="Paket tidak ada.")
    newval = 0 if plan["is_active"] else 1
    req.conn.execute("UPDATE plans SET is_active=? WHERE id=?", (newval, plan["id"]))
    req.conn.commit()
    db.audit(user["id"], "plan_toggle", f"plan={plan['id']}={newval}")
    return back("/admin/plans", ok="Status paket diubah.")


def plan_delete(req):
    user = require_admin(req)
    plan = plans.get_plan(req.conn, core.to_int(req.params["id"], 0))
    if not plan:
        return back("/admin/plans", err="Paket tidak ada.")
    used = req.conn.execute("SELECT COUNT(*) c FROM subscriptions WHERE plan_id=?",
                            (plan["id"],)).fetchone()["c"]
    if used:
        return back("/admin/plans",
                    err="Paket ini sudah dipakai langganan. Nonaktifkan saja, jangan dihapus.")
    req.conn.execute("DELETE FROM plans WHERE id=?", (plan["id"],))
    req.conn.commit()
    db.audit(user["id"], "plan_delete", f"plan={plan['id']}")
    return back("/admin/plans", ok="Paket dihapus.")


def backup_now(req):
    user = require_admin(req)
    path = db.backup("admin")
    db.audit(user["id"], "backup", path)
    return back("/admin/settings", ok="Backup dibuat: " + path.split("/")[-1])


def resellers(req):
    user = require_admin(req)
    rows = [dict(r) for r in req.conn.execute(
        "SELECT r.*, u.email uemail, u.name uname, "
        "(SELECT COUNT(*) FROM invitations i WHERE i.reseller_id=r.id) ninv "
        "FROM resellers r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC")]
    items = "".join(f"""<article class="card tight">
  <div class="inv-h"><b>{core.esc(r['brand_name'] or '(tanpa brand)')}</b>
    <span class="chip">{r['credit_balance']} kredit</span></div>
  <p class="muted small">{core.esc(r['uname'])} · {core.esc(r['uemail'])} · {r['ninv']} undangan klien</p>
  <form method="post" action="/admin/resellers/{r['id']}/credit" class="inline tight">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <input name="delta" inputmode="numeric" placeholder="+10 atau -5" required>
    <input name="reason" maxlength="80" placeholder="alasan" required>
    <button class="btn tiny" type="submit">Ubah saldo</button>
  </form>
</article>""" for r in rows)
    ledger = "".join(
        f"<tr><td>{core.esc(l['created_at'][:16].replace('T',' '))}</td>"
        f"<td>{core.esc(l['brand_name'] or '')}</td><td>{l['delta']:+d}</td>"
        f"<td>{core.esc(l['reason'])}</td></tr>"
        for l in req.conn.execute(
            "SELECT l.*, r.brand_name FROM credit_ledger l JOIN resellers r ON r.id=l.reseller_id "
            "ORDER BY l.id DESC LIMIT 50"))
    body = f"""
{core.flash_from_query(req.query)}
<h1>Reseller</h1>
<p class="muted small">Reseller dibuat dari halaman Pengguna. Topup masuk lewat antrean verifikasi pembayaran.</p>
{''.join(items) or '<div class="card"><p class="muted">Belum ada reseller.</p></div>'}
<div class="card"><h3>Riwayat kredit</h3>
<table class="tbl"><thead><tr><th>Waktu</th><th>Reseller</th><th>Delta</th><th>Alasan</th></tr></thead>
<tbody>{ledger or '<tr><td colspan="4" class="muted">Belum ada mutasi.</td></tr>'}</tbody></table></div>"""
    return html(core.layout_page("Reseller", body, user, active="/admin/resellers"))


def reseller_credit(req):
    user = require_admin(req)
    rid = int(req.params["id"])
    try:
        delta = int((req.form.get("delta") or "").strip())
    except ValueError:
        return back("/admin/resellers", err="Delta harus angka (contoh +10 atau -5).")
    reason = (req.form.get("reason") or "").strip()[:80]
    if not reason:
        return back("/admin/resellers", err="Isi alasan perubahan saldo.")
    row = req.conn.execute("SELECT * FROM resellers WHERE id=?", (rid,)).fetchone()
    if not row:
        return back("/admin/resellers", err="Reseller tidak ada.")
    if row["credit_balance"] + delta < 0:
        return back("/admin/resellers", err="Saldo tidak boleh minus.")
    req.conn.execute("UPDATE resellers SET credit_balance=credit_balance+? WHERE id=?", (delta, rid))
    req.conn.execute(
        "INSERT INTO credit_ledger(reseller_id,delta,reason,created_at) VALUES(?,?,?,?)",
        (rid, delta, reason, db.now()))
    req.conn.commit()
    db.audit(user["id"], "reseller_credit", f"{rid} {delta:+d} {reason}")
    return back("/admin/resellers", ok="Saldo reseller diperbarui.")


# --------------------------------------------------------------------------
# area reseller (bukan admin, tapi ikut file ini karena mirip)
# --------------------------------------------------------------------------
def _my_reseller(conn, user):
    row = conn.execute("SELECT * FROM resellers WHERE user_id=?", (user["id"],)).fetchone()
    return dict(row) if row else None


def reseller_home(req):
    if not req.user:
        raise Abort("Silakan masuk dulu.", 401)
    if req.user["role"] != "reseller":
        raise Abort("Halaman ini khusus reseller.", 403)
    r = _my_reseller(req.conn, req.user)
    if not r:
        raise Abort("Data reseller belum dibuat admin.", 404)
    settings = db.get_settings(req.conn)
    per = (settings.get("price_reseller_credit") or "").strip()
    invs = [dict(x) for x in req.conn.execute(
        "SELECT i.*, (SELECT COUNT(*) FROM rsvp s WHERE s.invitation_id=i.id) nrsvp "
        "FROM invitations i WHERE i.reseller_id=? ORDER BY i.id DESC", (r["id"],))]
    items = "".join(f"""<article class="card tight">
  <div class="inv-h"><b>{core.esc(i['title'])}</b><span class="chip">{core.esc(i['status'])}</span></div>
  <p class="muted small"><code>/u/{core.esc(i['slug'])}</code> · {i['views']} kunjungan · {i['nrsvp']} RSVP</p>
  <div class="row"><a class="btn tiny" href="/dashboard/i/{i['id']}">Kelola</a>
  <button class="btn tiny ghost" type="button" data-copy="{core.esc(core.abs_url('/u/' + i['slug'], settings))}">Salin link</button></div>
</article>""" for i in invs)
    logo = (f'<img class="qrisprev" src="/media/{core.esc(r["brand_logo"])}" alt="logo">'
            if core.MEDIA_RE.match(r["brand_logo"] or "") else "")
    body = f"""
{core.flash_from_query(req.query)}
<h1>Dashboard reseller</h1>
<div class="stats">
  <div class="stat"><span>Saldo kredit</span><b>{r['credit_balance']}</b></div>
  <div class="stat"><span>Harga per kredit</span><b>{core.rupiah(per) if per.isdigit() else 'belum diatur'}</b></div>
  <div class="stat"><span>Undangan klien</span><b>{len(invs)}</b></div>
</div>

<div class="card">
  <h3>Brand kamu</h3>
  <p class="muted small">Undangan klienmu tampil dengan nama dan logo ini, tanpa brand kami.</p>
  {logo}
  <form method="post" action="/reseller/brand" enctype="multipart/form-data" class="stack">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <label>Nama brand<input name="brand_name" maxlength="60" required value="{core.esc(r['brand_name'])}"></label>
    <label>Warna aksen<input name="brand_color" maxlength="20" value="{core.esc(r['brand_color'])}" placeholder="#8a6d3b"></label>
    <label>Logo (JPG/PNG, maks 8 MB)<input type="file" name="logo" accept="image/*"></label>
    <button class="btn tiny" type="submit">Simpan brand</button>
  </form>
</div>

<div class="card">
  <h3>Topup kredit</h3>
  <p class="muted small">Transfer manual ke rekening admin, lalu unggah bukti. Kredit masuk setelah admin verifikasi.</p>
  <form method="post" action="/reseller/topup" enctype="multipart/form-data" class="stack">
    <input type="hidden" name="_csrf" value="{core.esc(req.csrf)}">
    <label>Nominal transfer (Rp)<input name="amount" inputmode="numeric" required placeholder="100000"></label>
    <label>Jumlah kredit yang diminta<input name="credits" inputmode="numeric" required placeholder="10"></label>
    <label>Catatan<input name="note" maxlength="200" placeholder="Transfer BCA a.n. ..."></label>
    <label>Bukti transfer<input type="file" name="proof" accept="image/*,application/pdf" required></label>
    <button class="btn tiny" type="submit">Kirim bukti topup</button>
  </form>
</div>

<div class="card">
  <h3>Undangan klien</h3>
  <a class="btn tiny" href="/dashboard/new">+ Undangan klien baru</a>
  <p class="muted small">Template premium memakai kredit sesuai harga per kredit.</p>
  {''.join(items) or '<p class="muted small">Belum ada undangan klien.</p>'}
</div>"""
    return html(core.layout_page("Reseller", body, req.user, active="/reseller"))


def reseller_brand(req):
    if not req.user or req.user["role"] != "reseller":
        raise Abort("Khusus reseller.", 403)
    r = _my_reseller(req.conn, req.user)
    if not r:
        raise Abort("Data reseller tidak ada.", 404)
    brand = (req.form.get("brand_name") or "").strip()[:60]
    color = (req.form.get("brand_color") or "").strip()[:20]
    if len(brand) < 2:
        return back("/reseller", err="Nama brand minimal 2 karakter.")
    import re as _re
    if color and not _re.fullmatch(r"#[0-9a-fA-F]{3,8}", color):
        return back("/reseller", err="Warna harus format #rrggbb.")
    logo = r["brand_logo"]
    f = core.first_file(req, "logo")
    if f:
        try:
            logo = core.save_upload(f, "image")
        except core.UploadError as e:
            return back("/reseller", err=str(e))
        core.delete_upload(r["brand_logo"])
    req.conn.execute("UPDATE resellers SET brand_name=?, brand_color=?, brand_logo=? WHERE id=?",
                     (brand, color or r["brand_color"], logo, r["id"]))
    req.conn.commit()
    db.audit(req.user["id"], "reseller_brand", brand)
    return back("/reseller", ok="Brand tersimpan.")


def reseller_topup(req):
    if not req.user or req.user["role"] != "reseller":
        raise Abort("Khusus reseller.", 403)
    r = _my_reseller(req.conn, req.user)
    if not r:
        raise Abort("Data reseller tidak ada.", 404)
    amount = core.to_int(req.form.get("amount"), 0, 0)
    credits = core.to_int(req.form.get("credits"), 0, 0)
    if amount <= 0 or credits <= 0:
        return back("/reseller", err="Nominal dan jumlah kredit harus angka lebih dari 0.")
    f = core.first_file(req, "proof")
    if not f:
        return back("/reseller", err="Unggah bukti transfer.")
    try:
        proof = core.save_upload(f, "proof")
    except core.UploadError as e:
        return back("/reseller", err=str(e))
    req.conn.execute(
        "INSERT INTO payments(user_id,kind,reseller_id,amount,credits,method,proof_file,note,"
        "status,created_at) VALUES(?,?,?,?,?,'transfer',?,?,'pending',?)",
        (req.user["id"], "reseller_topup", r["id"], amount, credits,
         proof, (req.form.get("note") or "").strip()[:200], db.now()))
    req.conn.commit()
    db.audit(req.user["id"], "reseller_topup", f"amount={amount} credits={credits}")
    return back("/reseller", ok="Bukti topup terkirim. Menunggu verifikasi admin.")