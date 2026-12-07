# UndanganKita v1 — app undangan digital (siap deploy)

App Python murni stdlib (tanpa pip install, tanpa framework) untuk undangan digital:
landing, daftar/login, dashboard pengantin, editor undangan, RSVP, template, admin,
reseller, dan halaman undangan publik di `/u/<slug>`.

## Jalankan tanpa Docker

```
python3 app.py init     # sekali: bikin data/undangan.db, daftarkan template, akun admin
python3 app.py serve    # server di http://127.0.0.1:8090
```

Env yang dipakai:

| Env | Default | Arti |
|---|---|---|
| `PORT` | `8090` | Port server |
| `HOST` | `127.0.0.1` | Di container **wajib** `0.0.0.0` |
| `SI_SECRET_PASSWORD` | (kosong) | Password admin. Kalau kosong, dibuat acak di `data/admin_password.txt` |
| `UKITA_ADMIN_EMAIL` | `admin@undangankita.local` | Email akun admin |
| `UKITA_DB` | `data/undangan.db` | Lokasi file DB (opsional) |

## Jalankan dengan Docker

```
docker build -t undangan-v1 .
# isi password admin di file .env (jangan di-commit):
#   echo 'SI_SECRET_PASSWORD=isi-password-pilihanmu' > .env
docker run -d --name undangan-v1 -p 8090:8090 --env-file .env \
  -e HOST=0.0.0.0 -e PORT=8090 \
  -v undangan_data:/app/data -v undangan_uploads:/app/uploads -v undangan_backups:/app/backups \
  undangan-v1
```

atau `docker compose up --build` (lihat `docker-compose.yml`).

Cek sehat: `curl -s http://127.0.0.1:8090/healthz` → `{"ok": true, ...}`

## Isi repo

```
app.py            # entrypoint: init / serve / backup
ukita/            # modul app (db, web, views, invite, brand)
templates/        # template undangan (aset program, di-sync ke DB saat boot)
static/           # CSS & JS
Dockerfile        # image python:3.12-slim, non-root, healthcheck /healthz
docker-compose.yml
```

**Tidak** ada di repo (sengaja): `data/` (DB + password), `uploads/` (foto/musik user),
`backups/`, log. Ketiganya ada di volume saat runtime.

## Deploy ke Easypanel

Ikuti `DEPLOY-EASYPANEL.md` di folder `deploy/` pada paket asli
(domain `undanganmudah.my.id`, Destination Port `8090`).

## Sebelum push

- Jangan pernah commit `data/`, `uploads/`, `*.db`, atau file password.
- Password admin hanya lewat env panel, bukan di kode/git.
