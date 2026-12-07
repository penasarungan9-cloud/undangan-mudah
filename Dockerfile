# syntax=docker/dockerfile:1
#
# UndanganKita v1 — image mandiri untuk Easypanel (service terpisah, opsi b).
# Python 3.12 murni stdlib: TIDAK ada pip install, tidak ada requirements.txt.
# Build lokal:  docker build -f deploy/Dockerfile -t undangan-v1 .
# (jalankan dari root folder app, karena context butuh app.py, ukita/, templates/, static/)
FROM python:3.12-slim

# Log langsung keluar ke log panel (tidak nyangkut di buffer) + tidak bikin __pycache__.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# WAJIB 0.0.0.0 di container: kalau 127.0.0.1, proxy Easypanel tidak bisa menjangkau app.
ENV HOST=0.0.0.0 \
    PORT=8090 \
    UKITA_ADMIN_EMAIL=admin@undangankita.local

WORKDIR /app

# Hanya kode + aset program yang masuk image.
# templates/ & static/ ikut image karena keduanya aset program (template di-sync ke DB
# saat boot lewat invite.sync_templates), bukan data user.
# data/, uploads/, backups/ sengaja TIDAK di-copy: itu isi volume persisten (lihat .dockerignore).
COPY app.py ./
COPY ukita ./ukita
COPY templates ./templates
COPY static ./static

# User non-root. Pakai UID/GID numerik (10001) — tidak bergantung pada paket
# passwd/useradd di image dasar, jadi build lebih tahan gagal. Folder volume
# disiapkan di image supaya named volume baru mewarisi pemilik yang benar.
RUN mkdir -p /app/data /app/uploads /app/backups \
 && chown -R 10001:10001 /app

USER 10001:10001

EXPOSE 8090

# init hanya kalau DB belum ada (volume baru / deploy pertama).
# Kalau DB sudah ada, langsung serve — `serve` juga menjalankan bootstrap yang idempoten,
# jadi restart/redeploy tidak menghapus atau menimpa data lama.
CMD ["sh", "-c", "if [ ! -f /app/data/undangan.db ]; then python3 app.py init; fi; exec python3 app.py serve"]

# Cek sehat tanpa curl (image slim tidak punya curl). 200 dari /healthz = app hidup.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8090/healthz', timeout=3).status==200 else 1)"
