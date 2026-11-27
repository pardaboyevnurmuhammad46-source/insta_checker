#!/usr/bin/env bash
# Insta Checker sinovlari. Hammasi ALOHIDA yuk testi stack'ida (docker-compose.loadtest.yml, mock,
# http://localhost:8090) ishlaydi: asosiy sayt (8080) va uning bazasiga tegilmaydi. Istisno: "real".
#
#   ./loadtest.sh bitta       Bitta odam: ro'yxatdan o'tishdan sovg'agacha 12 qadam (maqsad: 12/12 ✅)
#   ./loadtest.sh aralash     Aralash yuk, LT_USERS (standart 75, ya'ni 50-100) odam, LT_DURATION (10m):
#                             XAVFSIZLIK va STATISTIKA tekshiruvlari, XATO qatorlari jadvali (maqsad: 0)
#   ./loadtest.sh sigim       Sig'im: SIGIM_STAGES ("50 100 200 300 400 600 800") bosqichlari,
#                             har biri SIGIM_DURATION (2m). Hisobot oxirida XULOSA qatori
#   ./loadtest.sh video       Video quvuri (LT_VIDEO_ONLY=1 bilan "aralash" ham shu): LT_USERS (15) odam,
#                             yuklash -> 9:16 -> Instagram -> AI -> statistika, har bosqich necha soniya
#   ./loadtest.sh verify      Oxirgi aralash/video testida Locust ko'rgan raqamlar = bazadagi?
#   ./loadtest.sh benchmark   Statistika tekshiruvi: 100k post, soatiga nechta, 1 millionga yetadimi
#   ./loadtest.sh real ...    HAQIQIY Instagram (asosiy sayt): loadtest/real_instagram.py ga qarang
#   ./loadtest.sh down        Test stack'ini to'xtatish
set -euo pipefail
cd "$(dirname "$0")"

COMPOSE="docker compose -f docker-compose.loadtest.yml"
HOST="${LT_HOST:-http://localhost:8090}"
LOCUST=./venv/bin/locust
RESULTS=loadtest/results
export LT_HOST="$HOST"

stack_up() {
  echo ">> Yuk testi stack'i ($HOST, mock rejim)..."
  mkdir -p "$RESULTS"
  # Kod volume orqali ulanadi: image faqat yo'q bo'lsa yoki LT_BUILD=1 da yig'iladi (requirements o'zgarsa)
  local build="true"
  if [ "${LT_BUILD:-0}" = "1" ] || ! docker image inspect insta_loadtest-app >/dev/null 2>&1; then build="$COMPOSE build web"; fi
  if ! { $build && $COMPOSE up -d; } > "$RESULTS/.stack_up.log" 2>&1; then
    echo "XATO: test stack'i ishga tushmadi:"; tail -20 "$RESULTS/.stack_up.log"; exit 1
  fi
  local h=""
  for _ in $(seq 1 90); do
    h=$(curl -s "$HOST/api/health/" || true)
    [[ "$h" == *'"dry_run":true'* ]] && break
    sleep 2
  done
  [[ "$h" == *'"dry_run":true'* ]] || { echo "XATO: mock rejimda javob yo'q: ${h:0:200}"; exit 1; }
  # Oldingi testlardan qolgan navbat (masalan benchmark) yangi testni buzmasin
  $COMPOSE exec -T worker celery -A config purge -f -Q stats,publish,video,ai >/dev/null 2>&1 || true
  $COMPOSE exec -T web python manage.py shell < loadtest/prepare.py 2>&1 | grep -v "objects imported"
}

new_out() {
  OUT="$RESULTS/$1_$(date -u +%Y%m%d_%H%M%S)"
  mkdir -p "$OUT"
  export LT_OUT="$OUT"
}

run_locust() {  # run_locust <prefix> <users> <duration> <user klasslari...>
  local prefix=$1 users=$2 duration=$3; shift 3
  local rate=$(( users / 10 )); [ "$rate" -lt 5 ] && rate=5
  $LOCUST -f loadtest/locustfile.py --host "$HOST" --headless -u "$users" -r "$rate" -t "$duration" \
    --csv "$OUT/$prefix" --only-summary "$@" > "$OUT/$prefix.log" 2>&1 || true
}

mode="${1:-}"
[ "$mode" = "aralash" ] && [ "${LT_VIDEO_ONLY:-0}" = "1" ] && mode=video

case "$mode" in
  bitta)
    stack_up
    ./venv/bin/python loadtest/journey.py
    ;;

  aralash)
    stack_up
    USERS="${LT_USERS:-75}"; DURATION="${LT_DURATION:-10m}"
    new_out aralash
    echo ">> Aralash yuk: $USERS odam (20 user : 1 admin), $DURATION. Natija: $OUT"
    run_locust aralash "$USERS" "$DURATION" PanelUser AdminUser
    python3 loadtest/report.py aralash "$OUT" aralash
    echo; echo ">> Baza bilan solishtirish: ./loadtest.sh verify"
    ;;

  video)
    stack_up
    USERS="${LT_USERS:-15}"; DURATION="${LT_DURATION:-10m}"
    new_out video
    echo ">> Video quvuri: $USERS odam, $DURATION. Natija: $OUT"
    run_locust video "$USERS" "$DURATION" VideoUser
    python3 loadtest/report.py video "$OUT" video
    echo; echo ">> Baza bilan solishtirish: ./loadtest.sh verify"
    ;;

  sigim)
    stack_up
    STAGES="${SIGIM_STAGES:-50 100 200 300 400 600 800}"; DURATION="${SIGIM_DURATION:-2m}"
    new_out sigim
    for U in $STAGES; do
      echo ">> Sig'im bosqichi: $U odam, $DURATION"
      run_locust "sigim$U" "$U" "$DURATION" PanelUser AdminUser
      sleep 30   # navbat bo'shasin, keyingi bosqich toza boshlansin
    done
    echo; python3 loadtest/report.py sigim "$OUT" $STAGES | tee "$OUT/xulosa.txt"
    ;;

  verify)
    LAST=$(ls -td "$RESULTS"/{aralash,video}_* 2>/dev/null | head -1 || true)
    [ -n "$LAST" ] && [ -f "$LAST/locust_counts.json" ] || { echo "XATO: avval ./loadtest.sh aralash (yoki video) ishga tushiring"; exit 1; }
    echo ">> Solishtirilmoqda: $LAST"
    $COMPOSE exec -T -e LT_COUNTS="/app/$LAST/locust_counts.json" web python manage.py shell < loadtest/verify.py 2>&1 | grep -v "objects imported"
    ;;

  benchmark)
    loadtest/benchmark_stats.sh
    ;;

  real)
    shift
    exec loadtest/real_instagram.sh "$@"
    ;;

  down)
    $COMPOSE stop
    ;;

  *)
    sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
