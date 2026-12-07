#!/usr/bin/env python3
"""UndanganKita v1 — platform undangan digital.

Jalankan:
  python3 app.py init          # siapkan DB, template, akun admin
  python3 app.py serve [port]  # jalankan server (default 8090)
  python3 app.py backup        # backup DB manual
"""
import os
import secrets
import sys
import time

from ukita import core, db, invite, views_admin, views_public, views_user, web

ADMIN_EMAIL = os.environ.get("UKITA_ADMIN_EMAIL", "admin@undangankita.local")
PASSWORD_FILE = os.path.join(core.BASE, "data", "admin_password.txt")


def admin_password():
    """Password admin: env SI_SECRET_PASSWORD, atau file data/admin_password.txt.

    Nilai dari spec tidak ditanam di kode (tidak ada literal password di repo).
    Kalau keduanya kosong, seed membuat password acak kuat dan menyimpannya di
    data/admin_password.txt (mode 0600) supaya admin tetap bisa masuk.
    """
    pwd = (os.environ.get("SI_SECRET_PASSWORD") or "").strip()
    if pwd:
        return pwd
    try:
        with open(PASSWORD_FILE, encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def _remember_password(pwd):
    os.makedirs(os.path.dirname(PASSWORD_FILE), exist_ok=True)
    fd = os.open(PASSWORD_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(pwd)


def seed_admin(conn):
    pwd = admin_password()
    row = conn.execute("SELECT * FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone()
    if row:
        if row["role"] != "admin":
            conn.execute("UPDATE users SET role='admin' WHERE id=?", (row["id"],))
            conn.commit()
        return row["id"]
    if not pwd:
        pwd = secrets.token_urlsafe(18)
        _remember_password(pwd)
        print(f"Password admin dibuat acak -> {PASSWORD_FILE} (chmod 600).")
    cur = conn.execute(
        "INSERT INTO users(email,password_hash,name,role,created_at) VALUES(?,?,?,'admin',?)",
        (ADMIN_EMAIL, core.hash_password(pwd), "Admin", db.now()))
    conn.commit()
    _remember_password(pwd)
    return cur.lastrowid


def bootstrap():
    db.init_db()
    conn = db.connect()
    try:
        invite.sync_templates(conn)
        uid = seed_admin(conn)
    finally:
        conn.close()
    core.site_secret(db.connect())
    return uid


def build_router():
    r = web.Router()
    p = views_public
    u = views_user
    a = views_admin

    r.add("GET", "/", p.landing)
    r.add("GET", "/healthz", lambda req: web.json_resp({"ok": True, "time": db.now()}))
    r.add("GET", "/register", p.register_get)
    r.add("POST", "/register", web.no_csrf(p.register_post))
    r.add("GET", "/login", p.login_get)
    r.add("POST", "/login", web.no_csrf(p.login_post))
    r.add("POST", "/logout", p.logout_post)

    r.add_re("GET", r"/u/(?P<slug>[a-z0-9-]{2,63})", p.invitation_view)
    r.add_re("POST", r"/u/(?P<slug>[a-z0-9-]{2,63})/rsvp", web.no_csrf(p.rsvp_post))

    r.add("GET", "/dashboard", u.dashboard)
    r.add("GET", "/dashboard/new", u.new_get)
    r.add("POST", "/dashboard/new", u.new_post)
    r.add_re("GET", r"/dashboard/i/(?P<id>\d+)", u.editor)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/save", u.save)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/cover", u.cover_upload)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/gallery", u.gallery_upload)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/gallery-del", u.gallery_delete)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/qris", u.qris_upload)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/music", u.music_save)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/music-upload", u.music_upload)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/activate", u.activate)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/use-plan", u.use_plan)
    r.add_re("POST", r"/dashboard/i/(?P<id>\d+)/delete", u.delete)
    r.add("GET", "/dashboard/billing", u.billing)
    r.add("POST", "/dashboard/billing/pay", u.pay_post)
    r.add("POST", "/dashboard/billing/plan", u.buy_plan)

    r.add("GET", "/admin", a.summary)
    r.add("GET", "/admin/payments", a.payments)
    r.add_re("POST", r"/admin/payments/(?P<id>\d+)/review", a.payment_review)
    r.add("GET", "/admin/users", a.users)
    r.add_re("POST", r"/admin/users/(?P<id>\d+)/toggle", a.user_toggle)
    r.add_re("POST", r"/admin/users/(?P<id>\d+)/reseller", a.user_make_reseller)
    r.add("GET", "/admin/invitations", a.invitations)
    r.add_re("POST", r"/admin/invitations/(?P<id>\d+)/status", a.invitation_status)
    r.add("GET", "/admin/templates", a.templates)
    r.add("POST", "/admin/templates/sync", a.template_sync)
    r.add_re("POST", r"/admin/templates/(?P<code>[a-z0-9-]+)/toggle", a.template_toggle)
    r.add("GET", "/admin/plans", a.admin_plans)
    r.add("POST", "/admin/plans/new", a.plan_new)
    r.add_re("POST", r"/admin/plans/(?P<id>\d+)/save", a.plan_save)
    r.add_re("POST", r"/admin/plans/(?P<id>\d+)/toggle", a.plan_toggle)
    r.add_re("POST", r"/admin/plans/(?P<id>\d+)/delete", a.plan_delete)
    r.add("GET", "/admin/settings", a.settings)
    r.add("POST", "/admin/settings", a.settings_save)
    r.add("POST", "/admin/backup", a.backup_now)
    r.add("GET", "/admin/resellers", a.resellers)
    r.add_re("POST", r"/admin/resellers/(?P<id>\d+)/credit", a.reseller_credit)

    r.add("GET", "/reseller", a.reseller_home)
    r.add("POST", "/reseller/brand", a.reseller_brand)
    r.add("POST", "/reseller/topup", a.reseller_topup)
    return r


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "serve"
    if cmd == "init":
        bootstrap()
        print(f"DB siap: {db.DB_PATH}")
        print(f"Admin: {ADMIN_EMAIL}")
        return 0
    if cmd == "backup":
        print("Backup:", db.backup("cli"))
        return 0
    if cmd == "serve":
        bootstrap()
        made = db.auto_backup_if_due()
        if made:
            print("Backup harian:", made)
        port = int(argv[2]) if len(argv) > 2 else int(os.environ.get("PORT", 8090))
        host = os.environ.get("HOST", "127.0.0.1")
        web.serve(port=port, host=host, router=build_router())
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))