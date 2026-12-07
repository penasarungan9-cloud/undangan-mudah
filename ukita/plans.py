"""Produk paket akun: daftar paket + saldo kuota premium per pengguna.

Model jual v1 ada DUA (keputusan Pak Aliv):
1. per undangan  -> payments.kind='invitation', membuka satu undangan premium.
2. paket akun    -> payments.kind='plan', memberi kuota premium + masa aktif.

Harga TIDAK PERNAH di-hardcode di sini: semua dari tabel plans / settings yang
diisi admin. Baris dengan price=0 berarti "belum diatur" dan tidak bisa dibeli.
"""
from datetime import datetime, timedelta, timezone

from . import db


def now_dt():
    return datetime.now(timezone.utc)


def fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def list_plans(conn, only_active=False):
    sql = "SELECT * FROM plans"
    if only_active:
        sql += " WHERE is_active=1"
    sql += " ORDER BY sort, id"
    return [dict(r) for r in conn.execute(sql)]


def get_plan(conn, plan_id):
    row = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
    return dict(row) if row else None


def active_subscriptions(conn, user_id):
    """Semua langganan yang belum kedaluwarsa (terbaru dulu)."""
    rows = conn.execute(
        "SELECT * FROM subscriptions WHERE user_id=? AND expires_at > ? "
        "ORDER BY expires_at", (user_id, db.now()))
    return [dict(r) for r in rows]


def quota_left(conn, user_id):
    return sum(max(0, s["quota_total"] - s["quota_used"])
               for s in active_subscriptions(conn, user_id))


def plan_status(conn, user_id):
    """Ringkasan untuk dashboard: ada paket aktif? sisa kuota? kapan habis?"""
    subs = active_subscriptions(conn, user_id)
    if not subs:
        return None
    names = []
    for s in subs:
        if s["plan_name"] and s["plan_name"] not in names:
            names.append(s["plan_name"])
    return {
        "subs": subs,
        "names": names,
        "quota_left": sum(max(0, s["quota_total"] - s["quota_used"]) for s in subs),
        "expires_at": max(s["expires_at"] for s in subs),
    }


def consume_quota(conn, user_id, reason="", invitation_id=None):
    """Potong 1 kuota dari langganan aktif yang paling cepat habis.

    Return True kalau berhasil. Tidak commit — pemanggil yang commit.
    """
    for s in active_subscriptions(conn, user_id):
        if s["quota_total"] - s["quota_used"] > 0:
            conn.execute(
                "UPDATE subscriptions SET quota_used=quota_used+1 WHERE id=?",
                (s["id"],))
            # Sengaja tanpa db.audit(): pemanggil masih memegang transaksi tulis
            # pada koneksi yang sama, audit lewat koneksi kedua akan mengunci DB.
            # Pemanggil mencatat audit setelah commit.
            return True
    return False


def grant(conn, user_id, plan, payment_id=None):
    """Aktifkan paket akun setelah pembayaran diverifikasi admin.

    Kalau user masih punya paket aktif, masa aktif disambung dari tanggal
    habis yang paling akhir dan kuota ditambahkan — bukan menimpa.
    """
    start = now_dt()
    for s in active_subscriptions(conn, user_id):
        try:
            exp = datetime.strptime(s["expires_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if exp > start:
            start = exp
    days = int(plan.get("duration_days") or 0)
    expires = start + timedelta(days=days) if days else start + timedelta(days=3650)
    conn.execute(
        "INSERT INTO subscriptions(user_id,plan_id,plan_name,starts_at,expires_at,"
        "quota_total,quota_used,payment_id,created_at) VALUES(?,?,?,?,?,?,0,?,?)",
        (user_id, plan["id"], plan["name"], fmt(start), fmt(expires),
         int(plan.get("quota_invitations") or 0), payment_id, db.now()))
    return expires