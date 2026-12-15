# Deployment (VPS, FDS 7.3)
1. Ubuntu VPS, Python 3.10+, `apt install nginx tesseract-ocr` (OCR optional).
2. `python -m venv venv && pip install -r requirements.txt psycopg2-binary`  (daphne is already in requirements)
3. Environment: `DJANGO_DEBUG=0`, a long random `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS=yourdomain`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://yourdomain`, `DATABASE_URL=postgres://…`, `GOOGLE_MAPS_API_KEY` if used.
4. `python manage.py migrate && python manage.py collectstatic --noinput && python manage.py createsuperuser`
   Create the Admin user with role *Admin* in Django admin (`/django-admin/`) or run `seed_demo` only on a staging box.
5. Run the ASGI server (needed for the real-time WebSocket): `daphne -b 127.0.0.1 -p 8000 config.asgi:application`, supervised by systemd, behind nginx with SSL. nginx must forward WebSockets: `location /ws/ { proxy_pass http://127.0.0.1:8000; proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade"; proxy_set_header Host $host; }`. Use PostgreSQL in production (SQLite is fine for demos). Previously: Gunicorn behind nginx with SSL (Let's Encrypt). nginx serves `/media/` (driver documents are private data: restrict access or serve through Django in production).
6. Daily cron: `python manage.py process_blocks` (applies due 10-day ID blocks and licence-expiry reminders).
7. Back up the database and `media/` regularly (FDS 7.5: the client keeps its own backups unless a managed service is agreed).
8. PWA/geolocation require **HTTPS**.

9. WhatsApp + e-mail: set the variables in `docs/MESSAGING.md`, then check Admin > WhatsApp & E-mail with a test message. Set `SITE_URL` so message links point to your domain.
