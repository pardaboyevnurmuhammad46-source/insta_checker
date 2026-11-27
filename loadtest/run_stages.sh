#!/usr/bin/env bash
# Bosqichma-bosqich yuk testi: 100 -> 300 -> 600 -> 1000 user, har biri 5 daqiqa.
#
#   loadtest/run_stages.sh                 # to'liq (4 bosqich, ~25 daqiqa)
#   STAGES="100" DURATION=1m loadtest/run_stages.sh   # qisqa sinov
#
# Nima qiladi:
#   1. .env ni zaxiralaydi va test rejimiga o'tkazadi:
#        INSTAGRAM_MODE=mock, POST_COOLDOWN_SECONDS=0, LOGIN_THROTTLE_RATE=100000/minute, LOADTEST_ALLOW_MOCK=1
#      (Locust hamma userni bitta IP dan kiritadi, 10/minute throttle hammasini 429 qiladi)
#   2. Konteynerlarni yangi sozlama bilan qayta ishga tushiradi, mock rejim yoqilganini tekshiradi.
#   3. 1000 ta test akkauntni tayyorlaydi (loadtest/prepare_users.py).
#   4. Har bosqichda Locust + publish monitor (SQL) ishlaydi.
#   5. Oxirida (xato yoki Ctrl+C bo'lsa ham) .env ni ESKI holiga qaytaradi va qayta ishga tushiradi.
set -euo pipefail
cd "$(dirname "$0")/.."

STAGES="${STAGES:-100 300 600 1000}"
DURATION="${DURATION:-5m}"
HOST="${HOST:-http://localhost:8080}"
OUT="loadtest/results/$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"

[ -f .env.loadtest_backup ] && { echo "XATO: .env.loadtest_backup bor (oldingi test tugallanmagan?). Tekshirib, .env ni tiklang va faylni o'chiring."; exit 1; }
cp .env .env.loadtest_backup

MONITOR_PID=""; STATS_PID=""
restore() {
  set +e
  kill $MONITOR_PID $STATS_PID 2>/dev/null
  # MUHIM: test akkauntlarini uzamiz. Aks holda real rejimda beat ularning soxta
  # dry_run_tok_ tokenlarini HAQIQIY Instagram'ga yuboradi (minglab xato so'rov).
  echo ">> Test akkauntlari uzilmoqda..."
  docker compose exec -T db psql -U "$(grep '^DB_USER=' .env | cut -d= -f2)" -d "$(grep '^DB_NAME=' .env | cut -d= -f2)" -tAc \
    "UPDATE tracker_instagramuser ig SET status='disconnected', access_token=NULL FROM auth_user u
     WHERE u.id = ig.user_id AND u.username LIKE 'loadtest%' AND ig.status = 'connected'" >/dev/null
  echo ">> .env eski holiga qaytarilmoqda..."
  mv .env.loadtest_backup .env
  docker compose up -d >/dev/null 2>&1
  echo ">> Tiklandi. INSTAGRAM_MODE=$(grep '^INSTAGRAM_MODE=' .env | cut -d= -f2)"
}
trap restore EXIT

set_env() {  # set_env KEY VALUE: bor bo'lsa almashtiradi, yo'q bo'lsa qo'shadi
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}
set_env INSTAGRAM_MODE mock
set_env POST_COOLDOWN_SECONDS 0
set_env LOGIN_THROTTLE_RATE 100000/minute
set_env LOADTEST_ALLOW_MOCK 1   # DEBUG=False da mock'ga ruxsat (faqat test vaqtida)

echo ">> Konteynerlar mock rejimda qayta ishga tushirilmoqda..."
docker compose up -d >/dev/null 2>&1
h=""
for _ in $(seq 1 60); do   # 2 daqiqagacha kutadi (db ham qayta ishga tushadi)
  h=$(curl -s "$HOST/api/health/" || true)
  [[ "$h" == *'"dry_run":true'* ]] && break
  sleep 2
done
[[ "$h" == *'"dry_run":true'* ]] || { echo "XATO: mock rejim yoqilmadi: ${h:0:200}"; exit 1; }
echo ">> Mock rejim yoqildi: $h"

# MUHIM: mock client har qanday postga soxta views (250) qaytaradi. Beat ishlab tursa,
# HAQIQIY userlarning postlari ham soxta raqam bilan yangilanib ketadi. Test faqat API va
# publish'ni o'lchaydi, davriy tekshiruv kerak emas: beat to'xtatiladi (restore qayta yoqadi).
docker compose stop beat >/dev/null 2>&1
echo ">> beat to'xtatildi (haqiqiy userlar ma'lumoti himoyalandi)"

docker compose exec -T web python manage.py shell < loadtest/prepare_users.py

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
  python3 loadtest/peak_resources.py "$OUT/resources_$U.txt" || true
  # Keyingi bosqich toza boshlansin: navbat bo'shashini 60s gacha kutamiz
  sleep 60
done

echo; echo ">> Barcha natijalar: $OUT"
