"""Satu-satunya sumber identitas brand platform.

Keputusan Pak Aliv (23 Nov): nama brand/domain BELUM final. Karena itu semua
teks brand di aplikasi diambil dari setting `brand_name` di DB (ubah lewat
/admin/settings, tanpa sentuh kode). Nilai cadangan bawaan hanya ada di file
ini, supaya tidak ada nama brand yang tersebar di modul lain.

Ganti nama permanen = ubah setting. Ganti nilai cadangan = ubah DEFAULT_NAME
di file ini saja.
"""

DEFAULT_NAME = "UndanganKita"
DEFAULT_TAGLINE = "Undangan digital rapi, siap sebar dalam hitungan menit."


def name(settings):
    """Nama brand aktif: setting admin, jatuh ke DEFAULT_NAME kalau kosong."""
    return ((settings or {}).get("brand_name") or "").strip() or DEFAULT_NAME


def tagline(settings):
    """Tagline halaman depan: setting admin, jatuh ke DEFAULT_TAGLINE."""
    return ((settings or {}).get("site_tagline") or "").strip() or DEFAULT_TAGLINE