#!/usr/bin/env bash
# Statistika tekshiruvi benchmark'i (alohida yuk testi stack'ida, asosiy saytga tegmaydi).
#
#   make benchmark-stats                                    # 100k post, 0,3-0,5 s API, 40 daqiqagacha
#   BENCH_POSTS=20000 DURATION_MIN=10 loadtest/benchmark_stats.sh   # qisqa sinov
#
# Tartib: stack (API kechikishi 0,3-0,5 s) -> beat to'xtatiladi -> 100k post seed -> navbat va
# hisoblagichlar tozalanadi -> beat yoqiladi (vaqt boshlanadi) -> har 30 s da o'lchov ->
# hamma post bir marta tekshirilguncha yoki DURATION_MIN tugaguncha -> hisobot (1M uchun hisob bilan).
set -euo pipefail
cd "$(dirname "$0")/.."

export LT_API_DELAY_MIN="${LT_API_DELAY_MIN:-0.3}" LT_API_DELAY_MAX="${LT_API_DELAY_MAX:-0.5}"
export BENCH_POSTS="${BENCH_POSTS:-100000}" BENCH_POSTS_PER_USER="${BENCH_POSTS_PER_USER:-5}"
DURATION_MIN="${DURATION_MIN:-40}"
COMPOSE="docker compose -f docker-compose.loadtest.yml"
OUT="loadtest/results/bench_stats_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
DB_USER=$(grep '^DB_USER=' .env | cut -d= -f2); DB_NAME=$(grep '^DB_NAME=' .env | cut -d= -f2)
q() { $COMPOSE exec -T db psql -U "$DB_USER" -d "$DB_NAME" -tA -F, -c "$1"; }
# Redis yordamchilari (rate limiter, hisoblagichlar, mock media) CELERY_BROKER_URL ya'ni db 0 da
rc() { $COMPOSE exec -T redis redis-cli "$@"; }

echo ">> Stack: API kechikishi ${LT_API_DELAY_MIN}-${LT_API_DELAY_MAX} s, worker concurrency ${LT_WORKER_CONCURRENCY:-6}"
{ { [ "${LT_BUILD:-0}" = "1" ] || ! docker image inspect insta_loadtest-app >/dev/null 2>&1; } && $COMPOSE build web; $COMPOSE up -d; } > "$OUT/stack_up.log" 2>&1 || { tail -20 "$OUT/stack_up.log"; exit 1; }
for _ in $(seq 1 90); do
  [[ "$(curl -s http://localhost:8090/api/health/ || true)" == *'"dry_run":true'* ]] && break; sleep 2
done
$COMPOSE exec -T web python -c "
import os; print('  konteynerdagi kechikish:', os.environ.get('DRY_RUN_API_DELAY_MIN'), '-', os.environ.get('DRY_RUN_API_DELAY_MAX'))"

$COMPOSE stop beat >/dev/null 2>&1
echo ">> ${BENCH_POSTS} ta post yaratilmoqda..."
$COMPOSE exec -T -e BENCH_POSTS -e BENCH_POSTS_PER_USER web python manage.py shell < loadtest/seed_stats_posts.py 2>&1 | grep -v "objects imported"

# Toza start: navbatdagi eski vazifalar, hisoblagichlar va beat qulfi
$COMPOSE exec -T worker celery -A config purge -f -Q stats,publish >/dev/null 2>&1 || true
rc -n 0 --scan --pattern 'dry_run:sim:counters:*' | xargs -r -n 500 $COMPOSE exec -T redis redis-cli -n 0 del >/dev/null || true
rc -n 0 del "lock:celery_beat:check_all_due_posts" >/dev/null

BENCH="tracker_post p JOIN tracker_uniquelink l ON l.id=p.link_id JOIN tracker_instagramuser ig ON ig.id=l.user_id AND ig.name LIKE 'bench%'"
START=$(date -u '+%Y-%m-%d %H:%M:%S'); START_TS=$(date +%s)
$COMPOSE start beat >/dev/null 2>&1
# Beat interval vazifani birinchi marta 300 s DAN KEYIN yuboradi: birinchi zarbani darhol beramiz,
# keyingilarini (har 5 daqiqa) beat o'zi yuboradi.
$COMPOSE exec -T web python -c "
import django, os; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); django.setup()
from tracker.tasks import check_all_due_posts_task; check_all_due_posts_task.delay()" >/dev/null
echo ">> Beat yoqildi, o'lchov boshlandi: $START UTC (har 30 s, ko'pi bilan ${DURATION_MIN} daqiqa)"

echo "soniya,tekshirildi,jami,stats_navbat,list_media_api,insights_api,metrics_api,worker_cpu" > "$OUT/samples.csv"
while true; do
  sleep 30
  el=$(( $(date +%s) - START_TS ))
  row=$(q "SELECT count(*) FILTER (WHERE p.last_checked_at >= '$START'), count(*) FROM $BENCH")
  qlen=$(rc -n 0 llen stats | tr -d '\r')
  c1=$(rc -n 0 get dry_run:sim:counters:list_recent_media | tr -d '\r'); c2=$(rc -n 0 get dry_run:sim:counters:get_media_insights | tr -d '\r')
  c3=$(rc -n 0 get dry_run:sim:counters:fetch_post_metrics | tr -d '\r')
  cpu=$(docker stats --no-stream --format '{{.CPUPerc}}' insta_loadtest-worker-1 | tr -d '%')
  echo "$el,$row,${qlen:-0},${c1:-0},${c2:-0},${c3:-0},$cpu" >> "$OUT/samples.csv"
  checked=${row%%,*}; total=${row##*,}
  printf "  %4d s: %7d / %d tekshirildi, stats navbatida %s ta vazifa, worker CPU %s%%\n" "$el" "$checked" "$total" "${qlen:-0}" "$cpu"
  [ "$checked" -ge "$total" ] && break
  [ "$el" -ge $(( DURATION_MIN * 60 )) ] && break
done

$COMPOSE exec -T db psql -U "$DB_USER" -d "$DB_NAME" -c "
  SELECT count(*) FILTER (WHERE p.last_checked_at >= '$START') AS tekshirildi,
         count(*) FILTER (WHERE p.error IS NOT NULL AND p.last_checked_at >= '$START') AS xato_bilan,
         count(*) FILTER (WHERE p.status='deleted') AS deleted_deb_belgilandi
  FROM $BENCH" | tee "$OUT/final.txt"
python3 loadtest/benchmark_report.py "$OUT/samples.csv" "${LT_WORKER_CONCURRENCY:-6}" | tee "$OUT/report.txt"
$COMPOSE stop beat >/dev/null 2>&1   # stack'ni bo'sh yuklamada qoldirmaslik uchun
echo ">> Natijalar: $OUT"
