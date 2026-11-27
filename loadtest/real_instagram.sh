#!/usr/bin/env bash
# HAQIQIY Instagram sinovi (asosiy sayt, real rejim): ./loadtest.sh real <InstagramUser ID> <video.mp4>
#   video.mp4: loyiha papkasi ichidagi haqiqiy video (3-90 s; 9:16 bo'lmasa avtomatik o'tkaziladi)
#   Tester akkauntga OCHIQ Reels joylanadi. Tasdiq: terminalda "yes" yoki REAL_CONFIRM=yes.
#   Akkauntlar ro'yxati: ./loadtest.sh real list
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${1:-}" = "list" ]; then
  docker compose exec -T web python manage.py shell 2>&1 <<'EOF' | grep -v "objects imported"
from tracker.models import InstagramUser
for ig in InstagramUser.objects.filter(status='connected').exclude(access_token__isnull=True).order_by('id'):
    if (ig.access_token or '').startswith(('IGAA', 'EAA')):
        print(f"#{ig.id:<5} {ig.name:<28} login={getattr(ig.user, 'username', '-')}")
EOF
  exit 0
fi

if [ $# -lt 2 ]; then
  echo "Foydalanish: ./loadtest.sh real <InstagramUser ID> <video.mp4>   (akkauntlar: ./loadtest.sh real list)"
  exit 1
fi
IG_ID="$1"; VIDEO="$2"
[ -f "$VIDEO" ] || { echo "XATO: $VIDEO topilmadi"; exit 1; }
case "$(realpath "$VIDEO")" in "$(pwd)"/*) ;; *) echo "XATO: video loyiha papkasi ichida bo'lsin (konteynerga /app orqali ko'rinadi)"; exit 1;; esac
REL=$(realpath --relative-to="$(pwd)" "$VIDEO")

if [ "${REAL_CONFIRM:-}" != "yes" ]; then
  [ -t 0 ] || { echo "XATO: tasdiq kerak (REAL_CONFIRM=yes)"; exit 1; }
  read -r -p "Akkaunt #$IG_ID ga HAQIQIY ochiq Reels joylanadi ($REL). Davom etamizmi? (yes): " ans
  [ "$ans" = "yes" ] || { echo "Bekor qilindi."; exit 1; }
fi

docker compose exec -T -e REAL_CONFIRM=yes -e REAL_IG_ID="$IG_ID" -e REAL_VIDEO="/app/$REL" \
  ${REAL_POLL_SECONDS:+-e REAL_POLL_SECONDS="$REAL_POLL_SECONDS"} \
  ${REAL_VIEWS_MINUTES:+-e REAL_VIEWS_MINUTES="$REAL_VIEWS_MINUTES"} \
  web python manage.py shell < loadtest/real_instagram.py 2>&1 | grep -v "objects imported"
