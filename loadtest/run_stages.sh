#!/usr/bin/env bash
# Bosqichma-bosqich yuk testi: 100 -> 300 -> 600 -> 1000 user, har biri 5 daqiqa.
#
#   loadtest/run_stages.sh                            # to'liq (~30 daqiqa)
#   STAGES="20" DURATION=1m loadtest/run_stages.sh    # qisqa sinov
#   KEEP=1 loadtest/run_stages.sh                     # oxirida test stack'ini o'chirmaslik
#
# ALOHIDA stack'da ishlaydi (docker-compose.loadtest.yml): o'z bazasi, Redis, worker va beat'i bor,
# sayt http://localhost:8090, mock rejim. Asosiy sayt (8080) real rejimda ishlashda davom etadi,
# uning .env fayli va bazasiga tegilmaydi.
set -euo pipefail
cd "$(dirname "$0")/.."

STAGES="${STAGES:-100 300 600 1000}"
DURATION="${DURATION:-5m}"
HOST="${HOST:-http://localhost:8090}"
export COMPOSE="docker compose -f docker-compose.loadtest.yml"
OUT="loadtest/results/$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"

MONITOR_PID=""; STATS_PID=""
cleanup() {
  set +e
  kill $MONITOR_PID $STATS_PID 2>/dev/null
  if [ "${KEEP:-0}" = "1" ]; then
    echo ">> Test stack'i ishlab turibdi ($HOST). O'chirish: make loadtest-down"
  else
    echo ">> Test stack'i to'xtatilmoqda (bazasi saqlanadi; to'liq o'chirish: make loadtest-down)..."
    $COMPOSE stop >/dev/null 2>&1
  fi
}
trap cleanup EXIT

echo ">> Yuk testi stack'i ishga tushirilmoqda ($HOST)..."
# Image bir marta yig'iladi (bir xil image nomli 4 xizmat parallel yig'ilsa poyga bo'ladi)
if ! { $COMPOSE build web && $COMPOSE up -d; } > "$OUT/stack_up.log" 2>&1; then
  echo "XATO: test stack'i ishga tushmadi:"; tail -20 "$OUT/stack_up.log"; exit 1
fi
h=""
for _ in $(seq 1 90); do   # 3 daqiqagacha kutadi (birinchi marta migratsiyalar bilan)
  h=$(curl -s "$HOST/api/health/" || true)
  [[ "$h" == *'"dry_run":true'* ]] && break
  sleep 2
done
[[ "$h" == *'"dry_run":true'* ]] || { echo "XATO: test stack'i mock rejimda ishga tushmadi: ${h:0:200}"; $COMPOSE logs web --tail 30; exit 1; }
echo ">> Tayyor: $h"

$COMPOSE exec -T web python manage.py shell < loadtest/prepare_users.py 2>&1 | grep -v "objects imported"

for U in $STAGES; do
  R=$(( U / 10 )); [ "$R" -lt 10 ] && R=10
  START=$(date -u '+%Y-%m-%d %H:%M:%S')
  echo; echo "=================== $U user, $DURATION (boshlandi: $START UTC) ==================="
  loadtest/publish_monitor.sh watch "$OUT/publish_queue_$U.csv" & MONITOR_PID=$!
  ( while true; do docker stats --no-stream --format "$(date -u +%T) {{.Name}} {{.MemUsage}} {{.CPUPerc}}" >> "$OUT/resources_$U.txt"; sleep 15; done ) & STATS_PID=$!
  ./venv/bin/locust -f loadtest/locustfile.py --host "$HOST" --headless \
      -u "$U" -r "$R" -t "$DURATION" --csv "$OUT/natija$U" --only-summary 2>"$OUT/locust_$U.log" || true
  kill "$MONITOR_PID" "$STATS_PID" 2>/dev/null || true; MONITOR_PID=""; STATS_PID=""
  echo "--- API natijasi ($U user) ---"
  python3 loadtest/summarize.py "$OUT/natija${U}_stats.csv"
  echo "--- Instagram'ga joylash (SQL, $U user) ---"
  loadtest/publish_monitor.sh report "$START"
  echo "--- Eng yuqori RAM/CPU (test davomida) ---"
  python3 loadtest/peak_resources.py "$OUT/resources_$U.txt" | grep -E "^lt-" || true
  sleep 60   # keyingi bosqich toza boshlansin: navbat bo'shasin
done

echo; echo ">> Barcha natijalar: $OUT"
