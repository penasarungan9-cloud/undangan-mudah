"""Skema + koneksi database SQLite untuk UndanganKita v1.

Satu file DB (data/undangan.db). Semua akses lewat helper di sini supaya
skema hanya didefinisikan di satu tempat.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone

from . import brand

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE, "data")
DB_PATH = os.environ.get("UKITA_DB") or os.path.join(DATA_DIR, "undangan.db")

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user'
                  CHECK (role IN ('user','admin','reseller')),
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    ip         TEXT
);

CREATE TABLE IF NOT EXISTS resellers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    brand_name     TEXT NOT NULL DEFAULT '',
    brand_color    TEXT NOT NULL DEFAULT '#8a6d3b',
    brand_logo     TEXT NOT NULL DEFAULT '',
    credit_balance INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invitations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reseller_id      INTEGER REFERENCES resellers(id),
    slug             TEXT NOT NULL UNIQUE,
    template_code    TEXT NOT NULL DEFAULT 'pernikahan-klasik',
    title            TEXT NOT NULL DEFAULT 'Undangan',
    data             TEXT NOT NULL DEFAULT '{}',
    status           TEXT NOT NULL DEFAULT 'draft'
                     CHECK (status IN ('draft','pending_payment','active','suspended')),
    premium_unlocked INTEGER NOT NULL DEFAULT 0,
    -- Batas masa aktif premium (ISO UTC). Kosong = belum pernah diaktifkan.
    -- Diisi saat aktivasi dari setting premium_duration_months (default 12 bulan).
    premium_until    TEXT NOT NULL DEFAULT '',
    views            INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rsvp (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    invitation_id INTEGER NOT NULL REFERENCES invitations(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    attendance    TEXT NOT NULL CHECK (attendance IN ('hadir','tidak')),
    guests        INTEGER NOT NULL DEFAULT 1,
    message       TEXT NOT NULL DEFAULT '',
    ip            TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rsvp_inv ON rsvp(invitation_id);

CREATE TABLE IF NOT EXISTS plans (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    code              TEXT NOT NULL UNIQUE,
    name              TEXT NOT NULL,
    price             INTEGER NOT NULL DEFAULT 0,   -- 0 = harga belum diatur
    duration_days     INTEGER NOT NULL DEFAULT 0,   -- 0 = tanpa masa aktif
    quota_invitations INTEGER NOT NULL DEFAULT 0,   -- 0 = tanpa kuota premium
    is_active         INTEGER NOT NULL DEFAULT 1,
    sort              INTEGER NOT NULL DEFAULT 100,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id     INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    plan_name   TEXT NOT NULL DEFAULT '',
    starts_at   TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    quota_total INTEGER NOT NULL DEFAULT 0,
    quota_used  INTEGER NOT NULL DEFAULT 0,
    payment_id  INTEGER REFERENCES payments(id),
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sub_user ON subscriptions(user_id);

CREATE TABLE IF NOT EXISTS payments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('invitation','reseller_topup','plan')),
    invitation_id INTEGER REFERENCES invitations(id) ON DELETE SET NULL,
    reseller_id   INTEGER REFERENCES resellers(id),
    plan_id       INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    amount        INTEGER NOT NULL DEFAULT 0,
    credits       INTEGER NOT NULL DEFAULT 0,
    method        TEXT NOT NULL DEFAULT 'transfer',
    proof_file    TEXT NOT NULL DEFAULT '',
    note          TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected')),
    admin_note    TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    reviewed_at   TEXT,
    reviewed_by   INTEGER REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_pay_status ON payments(status);

CREATE TABLE IF NOT EXISTS credit_ledger (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    reseller_id INTEGER NOT NULL REFERENCES resellers(id) ON DELETE CASCADE,
    delta       INTEGER NOT NULL,
    reason      TEXT NOT NULL DEFAULT '',
    payment_id  INTEGER REFERENCES payments(id),
    invitation_id INTEGER REFERENCES invitations(id),
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS templates (
    code       TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT 'pernikahan',
    is_premium INTEGER NOT NULL DEFAULT 0,
    is_active  INTEGER NOT NULL DEFAULT 1,
    sort       INTEGER NOT NULL DEFAULT 100,
    source     TEXT NOT NULL DEFAULT 'builtin'
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id   INTEGER,
    action     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""

# Nilai default setting. Harga sengaja KOSONG: menunggu keputusan Pak Aliv,
# aplikasi menampilkan "belum diatur" dan tidak mengarang angka. Nama brand
# juga hanya nilai kerja sementara dari ukita/brand.py (bukan hardcode).
DEFAULT_SETTINGS = {
    "price_premium": "",
    "price_reseller_credit": "",
    # Masa aktif undangan premium dalam bulan (keputusan Aliv 23 Nov: 12).
    # Dibaca saat aktivasi; ubah di /admin/settings, tanpa deploy ulang.
    "premium_duration_months": "12",
    "credits_per_premium": "1",
    "plan_free_max_invitations": "",
    "bank_name": "",
    "bank_account": "",
    "bank_holder": "",
    "qris_note": "",
    "contact_wa": "",
    "brand_name": brand.DEFAULT_NAME,
    "brand_color": "",
    "brand_logo": "",
    "site_tagline": brand.DEFAULT_TAGLINE,
    # Base URL absolut (mis. https://namadomain.id). Kosong = belum ada domain:
    # link tetap path relatif /u/<slug> dan tidak ada og:url.
    "site_url": "",
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _migrate_payments(conn):
    """DB lama: payments belum punya kind 'plan' / kolom plan_id.

    SQLite tidak bisa mengubah CHECK lewat ALTER, jadi tabel dibangun ulang
    sambil menyalin semua baris lama (data tidak hilang).
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='payments'"
    ).fetchone()
    if not row:
        return
    needs_rebuild = "'plan'" not in (row["sql"] or "")
    if not needs_rebuild:
        return
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.executescript("""
BEGIN;
ALTER TABLE payments RENAME TO payments_old;
CREATE TABLE payments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('invitation','reseller_topup','plan')),
    invitation_id INTEGER REFERENCES invitations(id) ON DELETE SET NULL,
    reseller_id   INTEGER REFERENCES resellers(id),
    plan_id       INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    amount        INTEGER NOT NULL DEFAULT 0,
    credits       INTEGER NOT NULL DEFAULT 0,
    method        TEXT NOT NULL DEFAULT 'transfer',
    proof_file    TEXT NOT NULL DEFAULT '',
    note          TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected')),
    admin_note    TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    reviewed_at   TEXT,
    reviewed_by   INTEGER REFERENCES users(id)
);
INSERT INTO payments (id,user_id,kind,invitation_id,reseller_id,amount,credits,method,
                      proof_file,note,status,admin_note,created_at,reviewed_at,reviewed_by)
SELECT id,user_id,kind,invitation_id,reseller_id,amount,credits,method,
       proof_file,note,status,admin_note,created_at,reviewed_at,reviewed_by
FROM payments_old;
DROP TABLE payments_old;
CREATE INDEX IF NOT EXISTS idx_pay_status ON payments(status);
COMMIT;
""")


def _migrate_invitations(conn):
    """DB lama: kolom premium_until belum ada. Tambahkan tanpa menghapus data."""
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(invitations)")]
    if not cols:          # DB baru: tabel dibuat oleh SCHEMA, sudah lengkap
        return
    if "premium_until" not in cols:
        conn.execute("ALTER TABLE invitations ADD COLUMN premium_until TEXT NOT NULL DEFAULT ''")


def init_db():
    conn = connect()
    try:
        _migrate_payments(conn)
        _migrate_invitations(conn)
        conn.executescript(SCHEMA)
        # Semua setting bawaan dipastikan ada. INSERT OR IGNORE tidak menimpa
        # nilai yang sudah diisi admin, dan setting baru ikut ditambahkan.
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        conn.commit()
    finally:
        conn.close()


def get_settings(conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        out = dict(DEFAULT_SETTINGS)
        for row in conn.execute("SELECT key,value FROM settings"):
            out[row["key"]] = row["value"]
        return out
    finally:
        if own:
            conn.close()


def set_setting(key, value, conn=None):
    own = conn is None
    conn = conn or connect()
    try:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, "" if value is None else str(value)),
        )
        conn.commit()
    finally:
        if own:
            conn.close()


def audit(actor_id, action, detail=""):
    conn = connect()
    try:
        conn.execute(
            "INSERT INTO audit_log(actor_id,action,detail,created_at) VALUES(?,?,?,?)",
            (actor_id, action, detail, now()),
        )
        conn.commit()
    finally:
        conn.close()


def backup(tag="manual"):
    """Salin DB pakai API backup sqlite (aman walau ada koneksi aktif)."""
    bdir = os.path.join(BASE, "backups")
    os.makedirs(bdir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(bdir, f"undangan-{stamp}-{tag}.db")
    src = sqlite3.connect(DB_PATH)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return dest


def auto_backup_if_due(hours=24):
    bdir = os.path.join(BASE, "backups")
    if not os.path.isdir(bdir):
        return backup("auto")
    files = [f for f in os.listdir(bdir) if f.endswith(".db")]
    if not files:
        return backup("auto")
    newest = max(os.path.getmtime(os.path.join(bdir, f)) for f in files)
    if (datetime.now().timestamp() - newest) > hours * 3600:
        return backup("auto")
    return None


def load_json(text, fallback=None):
    try:
        out = json.loads(text or "{}")
        return out if isinstance(out, dict) else (fallback or {})
    except (ValueError, TypeError):
        return fallback or {}