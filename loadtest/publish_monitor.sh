#!/usr/bin/env bash
# Instagram'ga joylash tezligini SQL bilan o'lchaydi (Locust buni ko'rmaydi).
#
#   loadtest/publish_monitor.sh watch  <csv_fayl>   # har 10 soniyada navbat holatini yozadi (Ctrl+C gacha)
#   loadtest/publish_monitor.sh report <boshlanish_vaqti_UTC>   # test tugagach yakuniy hisobot
#
# Faqat loadtest% userlarning postlari hisobga olinadi.
set -euo pipefail
cd "$(dirname "$0")/.."

DB_USER=$(grep '^DB_USER=' .env | cut -d= -f2)
DB_NAME=$(grep '^DB_NAME=' .env | cut -d= -f2)
# Standart: alohida yuk testi stack'ining bazasi (asosiy bazaga tegmaydi)
COMPOSE="${COMPOSE:-docker compose -f docker-compose.loadtest.yml}"
q() { $COMPOSE exec -T db psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 "$@"; }

LT_POSTS="tracker_post p
  JOIN tracker_uniquelink l ON l.id = p.link_id
  JOIN tracker_instagramuser ig ON ig.id = l.user_id
  JOIN auth_user u ON u.id = ig.user_id AND u.username LIKE 'loadtest%'"

case "${1:-}" in
  watch)
    out="${2:?csv fayl kerak}"
    echo "vaqt,navbatda(queued),joylanmoqda(publishing),oxirgi_1_daqiqada_joylandi" > "$out"
    while true; do
      q -tA -F, -c "SELECT to_char(now() AT TIME ZONE 'UTC','HH24:MI:SS'),
          count(*) FILTER (WHERE p.status='queued'),
          count(*) FILTER (WHERE p.status='publishing'),
          count(*) FILTER (WHERE p.status='published' AND p.posted_at > now() - interval '1 minute')
        FROM $LT_POSTS" >> "$out" || true
      sleep 10
    done
    ;;
  report)
    start="${2:?boshlanish vaqti kerak, masalan: 2026-11-27 10:00:00}"
    echo "== Test davomida joylangan postlar (har daqiqada) =="
    q -c "SELECT date_trunc('minute', p.posted_at) AS daqiqa, count(*) AS joylandi
          FROM $LT_POSTS WHERE p.status='published' AND p.posted_at >= '$start'
          GROUP BY 1 ORDER BY 1"
    echo "== Jami =="
    q -c "SELECT count(*) FILTER (WHERE p.status='published' AND p.posted_at >= '$start') AS joylandi,
                 count(*) FILTER (WHERE p.status IN ('queued','publishing')) AS hali_navbatda,
                 round(count(*) FILTER (WHERE p.status='published' AND p.posted_at >= '$start')::numeric
                   / GREATEST(EXTRACT(EPOCH FROM (now() - '$start'::timestamptz)) / 60, 1), 1) AS daqiqasiga_ortacha
          FROM $LT_POSTS"
    echo "== Xatolar (eng ko'p uchraydiganlari) =="
    q -c "SELECT left(p.error, 90) AS xato, count(*) FROM $LT_POSTS
          WHERE p.status='failed' AND p.error NOT LIKE 'Oldingi yuk testidan%'
            AND l.created_at >= '$start'
          GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
    ;;
  *)
    echo "Foydalanish: $0 watch <csv> | report '<YYYY-MM-DD HH:MM:SS>'"; exit 1 ;;
esac
