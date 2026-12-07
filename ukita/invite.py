"""Halaman undangan (publik) + slot template.

Template disimpan di folder templates/<kode>/:
  meta.json   -> {"name","category","is_premium","sort","palette":{...}}
  layout.html -> opsional; kalau tidak ada, dipakai templates/_base/layout.html
Sinta cukup menaruh folder baru di situ, aplikasi mendeteksi otomatis
(tidak perlu mengubah kode inti).
"""
import json
import os

from . import brand, core, db

BASE = core.BASE
TPL_DIR = core.TEMPLATE_DIR

# variabel warna default yang bisa ditimpa palet template
DEFAULT_PALETTE = {
    "bg": "#14110f",
    "surface": "#1f1b18",
    "text": "#f2ece4",
    "muted": "#b9aa97",
    "accent": "#c9a227",
    "accent_text": "#1a1508",
    "font_head": "'Cormorant Garamond', Georgia, serif",
    "font_body": "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
}


def scan_templates():
    """Baca folder template, kembalikan list dict meta. Folder '_base' dilewati."""
    out = []
    if not os.path.isdir(TPL_DIR):
        return out
    for code in sorted(os.listdir(TPL_DIR)):
        d = os.path.join(TPL_DIR, code)
        if not os.path.isdir(d) or code.startswith("_"):
            continue
        meta_path = os.path.join(d, "meta.json")
        if not os.path.exists(meta_path):
            continue
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        out.append({
            "code": code,
            "name": meta.get("name") or code.title(),
            "category": meta.get("category") or "pernikahan",
            "is_premium": 1 if meta.get("is_premium") else 0,
            "sort": int(meta.get("sort") or 100),
            "palette": {**DEFAULT_PALETTE, **(meta.get("palette") or {})},
        })
    return out


def sync_templates(conn):
    """Daftarkan template yang ada di disk ke DB (tanpa menghapus yang lama)."""
    found = scan_templates()
    for t in found:
        conn.execute(
            "INSERT INTO templates(code,name,category,is_premium,sort,source) "
            "VALUES(?,?,?,?,?,'disk') "
            "ON CONFLICT(code) DO UPDATE SET name=excluded.name,"
            "category=excluded.category, is_premium=excluded.is_premium, sort=excluded.sort",
            (t["code"], t["name"], t["category"], t["is_premium"], t["sort"]),
        )
    conn.commit()
    return found


def get_meta(code):
    for t in scan_templates():
        if t["code"] == code:
            return t
    return None


def palette_css(pal):
    return "\n".join(f"  --{k.replace('_', '-')}: {v};" for k, v in pal.items())


# --------------------------------------------------------------------------
# fragmen HTML undangan
# --------------------------------------------------------------------------
def _pair_title(data, template_row):
    cat = (template_row["category"] if template_row else "pernikahan") or "pernikahan"
    a = (data.get("name_a") or "").strip()
    b = (data.get("name_b") or "").strip()
    if cat == "khitanan":
        return a or "Putra Kami"
    return " & ".join(x for x in (a, b) if x) or "Nama Mempelai"


def _countdown_html(target_iso):
    if not target_iso:
        return ""
    return f"""
<section class="cd" id="countdown" data-target="{core.esc(target_iso)}">
  <div class="cd-box"><b data-cd="d">0</b><span>hari</span></div>
  <div class="cd-box"><b data-cd="h">0</b><span>jam</span></div>
  <div class="cd-box"><b data-cd="m">0</b><span>menit</span></div>
  <div class="cd-box"><b data-cd="s">0</b><span>detik</span></div>
</section>"""


def _event_card(label, date, time, place):
    if not (date or time or place):
        return ""
    when = ""
    if date:
        when = core.fmt_tanggal_id(date + "T00:00" if len(date) == 10 else date)
    if time:
        when = (when + " · " + time).strip(" ·")
    return f"""
  <div class="ev-card">
    <h4>{core.esc(label)}</h4>
    <p class="ev-when">{core.esc(when)}</p>
    {f'<p class="ev-place">{core.esc(place)}</p>' if place else ''}
  </div>"""


def _map_html(data):
    q = (data.get("maps_query") or "").strip()
    link = (data.get("maps_link") or "").strip()
    if not q and not link:
        return ""
    from urllib.parse import quote_plus
    if not q and link:
        q = link
    embed = "https://maps.google.com/maps?q=" + quote_plus(q) + "&output=embed"
    open_url = link or ("https://www.google.com/maps/search/?api=1&query=" + quote_plus(q))
    return f"""
<section class="sec">
  <h3>Lokasi Acara</h3>
  <div class="map"><iframe src="{core.esc(embed)}" loading="lazy"
    referrerpolicy="no-referrer-when-downgrade" title="Peta lokasi acara"></iframe></div>
  <a class="btn ghost" href="{core.esc(open_url)}" target="_blank" rel="noopener">Buka di Google Maps</a>
</section>"""


def _gallery_html(data):
    files = [f for f in (data.get("gallery") or []) if core.MEDIA_RE.match(f or "")]
    if not files:
        return ""
    items = "".join(
        f'<figure><img src="/media/{core.esc(f)}" alt="Foto acara" loading="lazy"></figure>'
        for f in files
    )
    return f'<section class="sec"><h3>Galeri</h3><div class="gal">{items}</div></section>'


def _envelope_html(data):
    banks = [b for b in (data.get("banks") or []) if (b.get("number") or "").strip()]
    qris = data.get("qris_file") or ""
    if not banks and not qris:
        return ""
    cards = []
    for b in banks:
        num = (b.get("number") or "").strip()
        cards.append(f"""
  <div class="bank">
    <div class="bank-row"><span class="bank-name">{core.esc(b.get("bank") or "Bank")}</span>
      <span class="bank-holder">{core.esc(b.get("holder") or "")}</span></div>
    <div class="bank-num"><code>{core.esc(num)}</code>
      <button type="button" class="copy" data-copy="{core.esc(num)}">Salin</button></div>
  </div>""")
    qris_html = ""
    if qris and core.MEDIA_RE.match(qris):
        qris_html = f"""
  <div class="qris"><p class="muted small">Scan QRIS untuk mengirim hadiah</p>
    <img src="/media/{core.esc(qris)}" alt="QRIS" loading="lazy"></div>"""
    return f"""
<section class="sec">
  <h3>Amplop Digital</h3>
  <p class="muted small">Doa dan kehadiranmu sudah cukup. Kalau ingin memberi tanda kasih, bisa lewat:</p>
  {''.join(cards)}{qris_html}
</section>"""


def _music_html(data):
    mtype = data.get("music_type") or "none"
    if mtype == "upload" and core.MEDIA_RE.match(data.get("music_file") or ""):
        src = "/media/" + data["music_file"]
        return f"""
<audio id="bgm" loop preload="none"><source src="{core.esc(src)}"></audio>
<button type="button" class="mute" id="muteBtn" aria-label="Nyalakan atau matikan musik">
  <span id="muteIcon">♪</span>
</button>"""
    if mtype == "youtube" and data.get("music_youtube_id"):
        vid = data["music_youtube_id"]
        return f"""
<div class="yt-audio" aria-hidden="true">
  <iframe id="ytbg" src="https://www.youtube.com/embed/{core.esc(vid)}?autoplay=1&loop=1&playlist={core.esc(vid)}&controls=0&mute=0"
    allow="autoplay; encrypted-media" title="Musik latar"></iframe>
</div>
<button type="button" class="mute" id="muteBtn" aria-label="Nyalakan atau matikan musik"><span id="muteIcon">♪</span></button>"""
    return ""


def _rsvp_html(inv, wishes):
    slug = core.esc(inv["slug"])
    wish_items = "".join(
        f"""<li><b>{core.esc(w["name"])}</b>
        <span class="tag {core.esc(w["attendance"])}">{'Hadir' if w["attendance"] == 'hadir' else 'Tidak hadir'}</span>
        <span class="muted small">· {w["guests"]} orang</span>
        <p>{core.esc(w["message"])}</p></li>"""
        for w in wishes
    ) or '<li class="muted">Belum ada ucapan. Jadi yang pertama!</li>'
    hadir = sum(1 for w in wishes if w["attendance"] == "hadir")
    tamu = sum(w["guests"] for w in wishes if w["attendance"] == "hadir")
    return f"""
<section class="sec" id="rsvp">
  <h3>RSVP &amp; Ucapan</h3>
  <p class="muted small">{hadir} ucapan hadir · {tamu} orang diperkirakan datang</p>
  <form id="rsvpForm" class="rsvp" method="post" action="/u/{slug}/rsvp">
    <input type="hidden" name="_csrf" value="{core.esc(inv["_csrf"])}">
    <label>Nama<input name="name" maxlength="80" required
      value="{core.esc(inv.get('_to') or '')}" placeholder="Nama kamu"></label>
    <label>Kehadiran
      <select name="attendance" required>
        <option value="hadir">Hadir</option>
        <option value="tidak">Tidak hadir</option>
      </select></label>
    <label>Jumlah orang<input name="guests" type="number" min="1" max="10" value="1"></label>
    <label>Ucapan<textarea name="message" rows="3" maxlength="500"
      placeholder="Tulis doa atau ucapan..."></textarea></label>
    <button class="btn" type="submit">Kirim</button>
    <p id="rsvpMsg" class="small" role="status"></p>
  </form>
  <ul class="wishes" id="wishes">{wish_items}</ul>
</section>"""


def _watermark_html(inv, reseller, settings):
    if reseller:
        logo = ""
        if reseller["brand_logo"] and core.MEDIA_RE.match(reseller["brand_logo"]):
            logo = f'<img src="/media/{core.esc(reseller["brand_logo"])}" alt="" class="brand-logo">'
        name = reseller["brand_name"] or "Reseller"
        return f'<div class="wm brand">{logo}<span>{core.esc(name)}</span></div>'
    if core.premium_active(inv):
        return ""
    b = brand.name(settings)
    return f'<div class="wm"><span>Dibuat dengan {core.esc(b)}</span></div>'


def build_context(inv, data, template_meta, reseller, settings, wishes, guest_name=""):
    cat = template_meta["category"] if template_meta else "pernikahan"
    title = _pair_title(data, {"category": cat})
    target = data.get("event_dt") or data.get("akad_dt") or ""
    brand_clean = brand.name(settings)
    reseller_brand = reseller["brand_name"] if reseller else ""

    cover_img = data.get("cover_file") if core.MEDIA_RE.match(data.get("cover_file") or "") else ""
    cover_css = f' style="background-image:url(/media/{cover_img})"' if cover_img else ""

    events = ""
    if data.get("akad_dt") or data.get("akad_place"):
        events += _event_card("Akad / Upacara", data.get("akad_dt", ""), data.get("akad_time", ""),
                              data.get("akad_place", ""))

    kicker = data.get("cover_kicker") or ("The Wedding Of" if cat == "pernikahan" else "")
    cover_html = (f'<section class="cover"{cover_css}><div class="cover-in">'
                  f'<p class="kicker">{core.esc(kicker)}</p>'
                  f'<h1>{core.esc(title)}</h1>'
                  f'<p class="cover-date">{core.esc(core.fmt_tanggal_id(target))}</p>'
                  f'{ctx_guest(guest_name)}</div></section>')
    if data.get("event_dt") or data.get("event_place"):
        events += _event_card(data.get("event_label") or "Resepsi", data.get("event_dt", ""),
                              data.get("event_time", ""), data.get("event_place", ""))

    ctx = {
        "TITLE": core.esc(title),
        "PAGE_TITLE": core.esc(f"{title} · {brand_clean}"),
        "META_DESC": core.esc((data.get("intro") or f"Undangan {title}")[:160]),
        "SLUG": core.esc(inv["slug"]),
        "THEME_CSS": palette_css(template_meta["palette"] if template_meta else DEFAULT_PALETTE),
        "CATEGORY": core.esc(cat),
        "GUEST_NAME": core.esc(guest_name),
        "GUEST_BLOCK": (f'<p class="guest">Kepada<br><b>{core.esc(guest_name)}</b></p>'
                        if guest_name else ""),
        "NAMES": core.esc(title),
        "NAME_A": core.esc(data.get("name_a", "")),
        "NAME_B": core.esc(data.get("name_b", "")),
        "NAME_A_FULL": core.esc(data.get("name_a_full", "")),
        "NAME_B_FULL": core.esc(data.get("name_b_full", "")),
        "NAME_A_PARENTS": core.esc(data.get("name_a_parents", "")),
        "NAME_B_PARENTS": core.esc(data.get("name_b_parents", "")),
        "DATE_TEXT": core.esc(core.fmt_tanggal_id(target)),
        "INTRO": core.esc(data.get("intro", "")),
        "CLOSING": core.esc(data.get("closing", "")),
        "QUOTE_HTML": (f'<section class="sec quote"><p>“{core.esc(data.get("quote_text"))}”</p>'
                       f'<cite>— {core.esc(data.get("quote_source"))}</cite></section>'
                       if data.get("quote_text") else ""),
        "COVER_HTML": cover_html,
        "COUNTDOWN_HTML": _countdown_html(target),
        "COUPLE_HTML": f"""<section class="sec">
  <div class="couple">
    <div><h3>{core.esc(data.get('name_a') or '')}</h3>
      <p class="muted small">{core.esc(data.get('name_a_full') or '')}</p>
      <p class="small">{core.esc(data.get('name_a_parents') or '')}</p></div>
    <div class="amp">&amp;</div>
    <div><h3>{core.esc(data.get('name_b') or '')}</h3>
      <p class="muted small">{core.esc(data.get('name_b_full') or '')}</p>
      <p class="small">{core.esc(data.get('name_b_parents') or '')}</p></div>
  </div></section>""",
        "EVENT_HTML": f'<section class="sec"><h3>Rangkaian Acara</h3>{events}</section>' if events else "",
        "MAP_HTML": _map_html(data),
        "GALLERY_HTML": _gallery_html(data),
        "ENVELOPE_HTML": _envelope_html(data),
        "RSVP_HTML": _rsvp_html(inv, wishes),
        "WISHES_HTML": "",
        "MUSIC_HTML": _music_html(data),
        "WATERMARK_HTML": _watermark_html(inv, reseller, settings),
        "BRAND_HTML": (f'<div class="wb">{core.esc(reseller_brand)}</div>'
                       if reseller_brand else ""),
        # Meta absolut hanya kalau admin sudah mengisi site_url (domain belum ada
        # di v1). Tanpa domain, tag og:url/og:image tidak dipasang sama sekali.
        "OG_URL_TAG": (f'<meta property="og:url" '
                       f'content="{core.esc(core.abs_url("/u/" + inv["slug"], settings))}">'
                       if core.site_base(settings) else ""),
        "OG_IMAGE_TAG": (f'<meta property="og:image" '
                         f'content="{core.esc(core.abs_url("/media/" + cover_img, settings))}">'
                         if cover_img and core.site_base(settings) else ""),
    }
    return ctx


def ctx_guest(name):
    return f'<p class="guest">Kepada<br><b>{core.esc(name)}</b></p>' if name else ""


def _fmt_dt_text(dt_value):
    """'2026-12-12T09:00' -> 'Sabtu, 12 Desember 2026' (fallback: apa adanya)."""
    dt_value = (dt_value or "").strip()
    if not dt_value:
        return ""
    try:
        return core.fmt_tanggal_id(dt_value)
    except (ValueError, TypeError):
        return dt_value


def _iso_for_js(dt_value):
    dt_value = (dt_value or "").strip()
    if not dt_value:
        return ""
    if len(dt_value) == 16:          # dari input datetime-local
        return dt_value + ":00Z"
    if len(dt_value) == 19:
        return dt_value + "Z"
    return dt_value


def _static_field_values(data, inv, template_meta, guest_name):
    """Nilai untuk atribut data-field milik template desain Sinta."""
    cat = (template_meta or {}).get("category") or "pernikahan"
    banks = [b for b in (data.get("banks") or []) if (b.get("number") or "").strip()]
    bank = banks[0] if banks else {}
    gal = [f for f in (data.get("gallery") or []) if core.MEDIA_RE.match(f or "")]
    cover = data.get("cover_file") if core.MEDIA_RE.match(data.get("cover_file") or "") else ""
    akad_dt = data.get("akad_dt") or ""
    main_dt = data.get("event_dt") or akad_dt
    if cat == "pernikahan":
        peran_a, peran_b = "Mempelai pria", "Mempelai wanita"
        acara1_nama = "Akad Nikah"
    elif cat == "khitanan":
        peran_a, peran_b = "Putra kami", ""
        acara1_nama = "Acara Khitanan"
    else:
        peran_a, peran_b = "Mempelai pria", "Mempelai wanita"
        acara1_nama = "Akad Nikah"

    def img(file, cls="", alt="Foto"):
        if not file:
            return '<span class="ph">Foto belum diisi</span>'
        return f'<img src="/media/{core.esc(file)}" alt="{core.esc(alt)}" loading="lazy">'

    vals = {
        "pembuka": data.get("cover_kicker") or ("The Wedding Of" if cat == "pernikahan" else "Undangan"),
        "nama_panggilan_a": data.get("name_a") or "",
        "nama_panggilan_b": data.get("name_b") or "",
        "nama_lengkap_a": data.get("name_a_full") or data.get("name_a") or "",
        "nama_lengkap_b": data.get("name_b_full") or data.get("name_b") or "",
        "orang_tua_a": data.get("name_a_parents") or "",
        "orang_tua_b": data.get("name_b_parents") or "",
        # Kosong kalau user tidak mengisi: renderer membuang tautan IG contoh.
        "ig_a": (data.get("ig_a") or "").strip(),
        "ig_b": (data.get("ig_b") or "").strip(),
        "peran_a": peran_a,
        "peran_b": peran_b,
        "salam": data.get("intro") or "",
        "sumber_kutipan": data.get("quote_source") or "",
        "tanggal_utama": _fmt_dt_text(main_dt),
        "tanggal_utama_2": _fmt_dt_text(main_dt),
        "lokasi_utama": data.get("event_place") or data.get("akad_place") or "",
        "nama_tamu": guest_name or "Tamu Undangan",
        "peta_nama": data.get("event_place") or data.get("akad_place") or data.get("maps_query") or "",
        "acara1_nama": data.get("akad_label") or acara1_nama,
        "acara1_tanggal": _fmt_dt_text(akad_dt or main_dt),
        "acara1_waktu": data.get("akad_time") or "",
        "acara1_tempat": data.get("akad_place") or "",
        "acara1_alamat": data.get("maps_query") or "",
        "acara1_peta": "Buka peta lokasi",
        "acara2_nama": data.get("event_label") or "Resepsi",
        "acara2_tanggal": _fmt_dt_text(data.get("event_dt") or ""),
        "acara2_waktu": data.get("event_time") or "",
        "acara2_tempat": data.get("event_place") or "",
        "acara2_alamat": data.get("maps_query") or "",
        "acara2_peta": "Buka peta lokasi",
        "bank_nama": bank.get("bank") or "",
        "bank_nomor": bank.get("number") or "",
        "bank_pemilik": bank.get("holder") or "",
        "foto_sampul": img(cover or (gal[0] if gal else ""), alt="Foto sampul"),
        "foto_a": img(gal[0] if gal else "", alt="Foto 1"),
        "foto_b": img(gal[1] if len(gal) > 1 else "", alt="Foto 2"),
    }
    for i in range(0, 6):
        vals[f"foto_galeri_{i+1}"] = img(gal[i] if len(gal) > i else "", alt=f"Foto {i+1}")
    return vals


def render_static(layout, inv, data, template_meta, reseller, settings, wishes, guest_name=""):
    """Render template desain (format Sinta): isi data-field, atribut, dan ucapan.

    Template jenis ini membawa markup + JS sendiri; yang kita lakukan hanya
    mengganti isi yang ditandai data-field dan beberapa atribut data-*.
    """
    import re as _re
    from urllib.parse import quote_plus

    page = layout
    vals = _static_field_values(data, inv, template_meta, guest_name)
    raw_fields = {f"foto_{k}" for k in ("sampul", "a", "b")}
    raw_fields |= {f"foto_galeri_{i}" for i in range(1, 7)}

    for key, val in vals.items():
        pat = _re.compile(r'(<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*\bdata-field="%s"[^>]*>)(.*?)(</\2>)'
                          % _re.escape(key), _re.S)
        repl = val if key in raw_fields else core.esc(val)
        page = pat.sub(lambda m, r=repl: m.group(1) + r + m.group(4), page, count=1)

    # --- atribut waktu, RSVP, musik, peta ---
    iso = _iso_for_js(data.get("event_dt") or data.get("akad_dt") or "")
    page = _re.sub(r'(<[^>]*data-countdown[^>]*data-date=")[^"]*(")',
                   lambda m: m.group(1) + core.esc(iso) + m.group(2), page, count=1)
    if not iso:
        page = page.replace('data-countdown', 'data-countdown hidden', 1)

    token = core.esc(inv.get("_csrf") or "")
    page = page.replace("<form class=\"form reveal\" data-rsvp",
                        f'<form class="form reveal" data-rsvp data-endpoint="/u/{core.esc(inv["slug"])}/rsvp?t={token}"', 1)

    music = data.get("music_file") if core.MEDIA_RE.match(data.get("music_file") or "") else ""
    if music:
        page = page.replace('<audio data-audio preload="none" loop>',
                            f'<audio data-audio preload="none" loop src="/media/{core.esc(music)}">', 1)
    page = page.replace('Musik belum diisi (contoh)', 'Musik belum diisi')

    maps_q = (data.get("maps_query") or "").strip()
    maps_link = (data.get("maps_link") or "").strip()
    if maps_link or maps_q:
        open_url = maps_link or ("https://www.google.com/maps/search/?api=1&query=" + quote_plus(maps_q))
        page = _re.sub(r'<a class="btn btn--ghost" data-maps[^>]*>',
                       f'<a class="btn btn--ghost" href="{core.esc(open_url)}" target="_blank" rel="noopener">',
                       page)
        # peta embed: pakai Google Maps embed supaya tidak menunjuk titik contoh
        if maps_q:
            embed = "https://maps.google.com/maps?q=" + quote_plus(maps_q) + "&output=embed"
            page = _re.sub(r'(<iframe title="Peta lokasi acara[^"]*"[^>]*\bsrc=")[^"]*(")',
                           lambda m: m.group(1) + core.esc(embed) + m.group(2), page)
    else:
        page = _re.sub(r'<a class="btn btn--ghost" data-maps[^>]*>.*?</a>\s*', "", page, flags=_re.S)
        page = _re.sub(r'<div class="map-wrap">.*?</div>\s*(?=<div class="sec__foot|</div>)', "", page, flags=_re.S)

    # acara yang tidak diisi: buang kartunya
    if not (data.get("akad_dt") or data.get("akad_place")):
        page = _re.sub(r'<article class="event reveal">(?:(?!</article>).)*data-field="acara1_nama".*?</article>\s*',
                       "", page, flags=_re.S)
    if not (data.get("event_dt") or data.get("event_place")):
        page = _re.sub(r'<article class="event reveal">(?:(?!</article>).)*data-field="acara2_nama".*?</article>\s*',
                       "", page, flags=_re.S)

    # QRIS: tampilkan gambar kalau ada, kalau tidak buang kartunya
    qris = data.get("qris_file") or ""
    if qris and core.MEDIA_RE.match(qris):
        page = page.replace('<div class="qris"><span>Gambar QRIS<br>diunggah pemilik undangan</span></div>',
                            f'<div class="qris"><img src="/media/{core.esc(qris)}" alt="QRIS" loading="lazy"></div>')
    else:
        # Buang HANYA kartu QRIS: mulai dari judulnya, berhenti di hint penutupnya.
        # (Regex lama ikut menelan kartu rekening karena mencari '</div></div>'.)
        page = _re.sub(r'<div class="gift-card reveal">\s*<p class="gift-card__bank">QRIS \(contoh\)</p>'
                       r'.*?<p class="hint"[^>]*>[^<]*</p>\s*</div>\s*', "", page, flags=_re.S)
    page = _re.sub(r'<p class="hint" style="margin-top:10px">Nomor dan QR di atas contoh[^<]*</p>\s*', "", page)

    # rekening kosong -> sembunyikan kartu bank contoh
    if not (vals.get("bank_nomor") or "").strip():
        page = _re.sub(r'<div class="gift-card reveal">(?:(?!</div>\s*<div class="gift-card).)*data-field="bank_nomor".*?</div>\s*',
                       "", page, flags=_re.S)
    else:
        # tombol "Salin nomor" harus menyalin nomor asli, bukan nomor contoh
        page = _re.sub(r'(<button[^>]*\bdata-copy=")[^"]*(")',
                       lambda m: m.group(1) + core.esc(vals["bank_nomor"]) + m.group(2), page, count=1)

    # Instagram kosong -> buang tautannya (jangan tinggalkan akun contoh)
    for ig_key in ("ig_a", "ig_b"):
        if not (vals.get(ig_key) or "").strip():
            page = _re.sub(r'<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*\bdata-field="%s"[^>]*>.*?</\1>\s*'
                           % ig_key, "", page, flags=_re.S)
    page = page.replace('Peta lokasi acara (contoh)', 'Peta lokasi acara')

    # --- ucapan tamu ---
    items = []
    for w in wishes or []:
        hadir = "Hadir" if w.get("attendance") == "hadir" else ("Tidak hadir" if w.get("attendance") == "tidak" else "Konfirmasi")
        items.append(
            '<article class="wish"><div class="wish__top"><span class="wish__name">%s</span>'
            '<span class="wish__time">%s</span></div><p class="wish__msg">%s</p>'
            '<span class="wish__tag">%s</span></article>'
            % (core.esc(w.get("name") or ""), core.esc((w.get("created_at") or "")[:10]),
               core.esc(w.get("message") or ""), hadir))
    page = _re.sub(r'(<div class="wishes" id="wishes-list"[^>]*>).*?(</div>\s*<p class="note">)',
                   lambda m: m.group(1) + "".join(items) + m.group(2), page, flags=_re.S)
    page = page.replace('<p class="note">Contoh tampilan ucapan', '<p class="note" hidden>Contoh tampilan ucapan')
    page = _re.sub(r'<p class="note">Contoh tampilan ucapan[^<]*</p>', "", page)
    page = page.replace('<p>Foto contoh</p>', '<p>Foto</p>')
    page = page.replace('Lokasi dan jam di bawah ini contoh. Peta bisa diganti titik aslinya saat undangan dipakai.',
                        'Lokasi dan jam acara.')

    # --- brand, judul, watermark ---
    bname = (reseller["brand_name"] if reseller and reseller["brand_name"] else brand.name(settings))
    page = page.replace('<b>UndanganKita</b>', f'<b>{core.esc(bname)}</b>')
    title = _pair_title(data, template_meta)
    page = _re.sub(r'<title>.*?</title>',
                   f'<title>{core.esc(title)} · {core.esc(bname)}</title>', page, flags=_re.S, count=1)
    return page


def render_invitation(inv, data, template_meta, reseller, settings, wishes, guest_name=""):
    ctx = build_context(inv, data, template_meta, reseller, settings, wishes, guest_name)
    layout = ""
    if template_meta:
        layout = core.read_text(os.path.join(TPL_DIR, template_meta["code"], "layout.html"), "")
    if not layout:
        layout = core.read_text(os.path.join(TPL_DIR, "_base", "layout.html"), "")
    if "data-field=" in layout:      # template desain (format Sinta)
        page = render_static(layout, inv, data, template_meta, reseller, settings, wishes, guest_name)
        if core.site_base(settings):
            cover = data.get("cover_file") if core.MEDIA_RE.match(data.get("cover_file") or "") else ""
            tags = ('<meta property="og:url" content="%s">'
                    % core.esc(core.abs_url("/u/" + inv["slug"], settings)))
            if cover:
                tags += ('<meta property="og:image" content="%s">'
                         % core.esc(core.abs_url("/media/" + cover, settings)))
            page = page.replace("</head>", tags + "\n</head>", 1)
        return page
    body = core.render_text(layout, ctx)
    return core.render_text(body, ctx)  # dua tahap: fragmen boleh berisi placeholder