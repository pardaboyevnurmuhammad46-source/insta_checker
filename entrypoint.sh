#!/bin/sh
# web konteyneri: migratsiya, static, admin yaratish, gunicorn
set -e

python manage.py migrate --noinput
python manage.py collectstatic --noinput

# .env da DJANGO_SUPERUSER_USERNAME va DJANGO_SUPERUSER_PASSWORD bo'lsa admin yaratiladi (bor bo'lsa o'tkaziladi)
if [ -n "$DJANGO_SUPERUSER_USERNAME" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  python manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" 2>/dev/null \
    && echo "Admin yaratildi: $DJANGO_SUPERUSER_USERNAME" || echo "Admin allaqachon mavjud."
fi

exec gunicorn config.wsgi:application \
  --bind 0.0.0.0:8000 \
  --workers "${GUNICORN_WORKERS:-4}" --threads "${GUNICORN_THREADS:-8}" --worker-class gthread \
  --timeout 120 --max-requests 2000 --max-requests-jitter 200 \
  --access-logfile - --error-logfile -
