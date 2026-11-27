#!/usr/bin/env bash
# Yuklama sinovi — oson buyruqlar. Hammasi ALOHIDA sinov stack'ida (fake rejim, o'z bazasi):
# haqiqiy saytga, bazaga va Instagram'ga tegmaydi.
#
#   ./loadtest.sh start            sinov stack'ini ishga tushirish   (sayt: http://localhost:8080)
#   ./loadtest.sh start-real       REAL Instagram bilan (o'z akkauntingizni ulaysiz). Sinov bazasi tozalanadi,
#                                  ngrok domeni sinov stack'iga o'tadi — asosiy sayt tashqaridan vaqtincha ochilmaydi
#   ./loadtest.sh seed 2000        2000 ta sinov useri + link + lt_admin (parol: parol123)
#   ./loadtest.sh ui               Locust paneli: http://localhost:8089, to'g'rilik: http://localhost:8089/natija
#   ./loadtest.sh bitta            BITTA ODAM: ro'yxat -> Instagram ulash -> obunachi -> video -> Instagram'da -> statistika
#                                  -> Instagram'dan qo'shish -> bosh sahifa -> xavfsizlik -> AI. Har qadam ✅/❌ (yengil)
#   ./loadtest.sh video 20 2       ASOSIY: 20 odam akkaunt ulab har biri 2 ta O'Z VIDEOSINI yuklaydi ->
#                                  nechta video, har bosqich vaqti, navbat, 1 video = nechta API, nechta token kerak
#   ./loadtest.sh sigim [50,100,200,300,500]  NECHTA ODAM SIG'ADI: har bosqich 2 daqiqa, sayt sekinlashguncha
#                                  (95% javob > 2 s yoki xato > 1% -> to'xtaydi). RAM ko'p yeydi — asosiy saytni to'xtating
#   ./loadtest.sh test 300 5m      umumiy: 300 odam 5 daqiqa -> tezlik + to'g'rilik + bazadagi tekshiruv
#   ./loadtest.sh verify           Locust'dan keyin: bazada har odamning ma'lumoti to'g'ri yozilganmi
#   ./loadtest.sh run 300 4m       panelsiz: 300 user, 4 daqiqa -> natija jadvali + loadtest_natija/ papkasi
#   ./loadtest.sh report           fon jarayonlari: joylash tezligi, AI, statistika, sovg'alar
#   ./loadtest.sh checks           hamma postni hozir tekshirishga qo'yib, tekshiruv tezligini o'lchash
#   ./loadtest.sh stop             sinov stack'ini to'liq o'chirish (bazasi bilan)
set -euo pipefail
cd "$(dirname "$0")"

export HTTP_PORT=8080 FLOWER_PORT=5556 DB_HOST_PORT=5434 ADMINER_PORT=8082
LT=(docker compose -p insta_lt -f docker-compose.yml -f docker-compose.loadtest.yml)
LOCUST=venv/bin/locust
URL=http://localhost:8080

# Image internet yo'qligi sababli qayta qurilmagan bo'lsa — o'zgargan test fayllari sinov konteynerlariga
# nusxalanadi va o'sha konteynerlar qayta ishga tushadi (faqat insta_lt, asosiy saytga tegmaydi)
# SYNC_FILES="tracker/instagram.py tracker/management/commands/loadtest.py"  # eski
SYNC_FILES="tracker/instagram.py tracker/management/commands/loadtest.py tracker/api.py tracker/tasks.py config/settings.py tracker/models.py tracker/migrations/0005_post_reach_shares_saved.py"
# web qayta ishga tushganda entrypoint.sh migratsiyani o'zi qiladi (yangi ustunlar: reach, shares, saved)
sync_code() {
  local changed=""
  for svc in web worker-publish worker-checks worker-ai beat; do
    c="insta_lt-$svc-1"
    for f in $SYNC_FILES; do
      [ "$(docker exec "$c" md5sum "/app/$f" 2>/dev/null | cut -d' ' -f1)" = "$(md5sum "$f" | cut -d' ' -f1)" ] && continue
      docker cp "$f" "$c:/app/$f" && changed="$changed $c"
    done
  done
  changed=$(echo $changed | tr ' ' '\n' | sort -u | tr '\n' ' ')
  if [ -n "${changed// /}" ]; then
    echo "Yangi kod sinov konteynerlariga yuklandi, qayta ishga tushirilmoqda: $changed"
    docker restart $changed >/dev/null
    for _ in $(seq 1 30); do
      [ "$(docker inspect -f '{{.State.Health.Status}}' insta_lt-web-1)" = healthy ] && break; sleep 2
    done
  fi
  # yangi ustunlar bo'lsa bazaga qo'shiladi (aks holda workerlar "column does not exist" bilan yiqiladi)
  "${LT[@]}" exec -T web python manage.py migrate --noinput | grep -v "No migrations to apply" || true
}

# o'z videosi sinovi uchun test videolar (ffmpeg): turli hajm, format, xato holat
make_videos() {
  local d=loadtest_media/test_videos; mkdir -p "$d"
  [ -f "$d/01_tayyor_15s.mp4" ] || ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=720x1280:rate=30:duration=15 \
      -f lavfi -i sine=frequency=440:duration=15 -c:v libx264 -preset veryfast -b:v 1M -pix_fmt yuv420p -c:a aac -shortest "$d/01_tayyor_15s.mp4"
  [ -f "$d/02_katta_60s.mp4" ] || ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=1080x1920:rate=30:duration=60 \
      -f lavfi -i sine=frequency=300:duration=60 -c:v libx264 -preset veryfast -b:v 6M -pix_fmt yuv420p -c:a aac -shortest "$d/02_katta_60s.mp4"
  # boshqa kodek, ovozsiz -> server ffmpeg bilan o'girishi va jim ovoz qo'shishi kerak
  [ -f "$d/03_ogirish_30s.mov" ] || ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=720x1280:rate=30:duration=30 \
      -c:v mpeg4 -q:v 5 -an "$d/03_ogirish_30s.mov"
  # juda qisqa -> "Davomiylik 3–90 soniya" deb rad etilishi kerak
  [ -f "$d/04_qisqa_2s.mp4" ] || ffmpeg -loglevel error -y -f lavfi -i testsrc2=size=720x1280:rate=30:duration=2 \
      -f lavfi -i sine=duration=2 -c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac -shortest "$d/04_qisqa_2s.mp4"
  ls -lh "$d" | awk 'NR>1 {print "  test video:", $9, $5}'
}

# XULOSA haqiqiy sayt limitlari bilan hisoblansin (sinov stack'ida limitlar o'chirilgan)
real_env() {
  echo "-e REAL_DAILY_LIMIT=$(grep -E '^MAX_POSTS_PER_USER_PER_DAY=' .env | cut -d= -f2 || echo 25)" \
       "-e REAL_COOLDOWN=$(grep -E '^POST_COOLDOWN_SECONDS=' .env | cut -d= -f2 || echo 300)"
}

need_locust() {
  [ -x "$LOCUST" ] || { echo "Locust o'rnatilmagan: venv/bin/pip install locust"; exit 1; }
}

case "${1:-}" in
  start)
    mkdir -p loadtest_media
    free -m | awk 'NR==2 && $7 < 1500 {print "DIQQAT: bo`sh RAM " $7 " MB. Kam bo`lsa avval asosiy saytni to`xtating: docker compose stop"}'
    "${LT[@]}" up -d --build
    echo "Kutilmoqda..."; sleep 30
    "${LT[@]}" ps --format '{{.Service}}: {{.Status}}'
    echo "Tayyor: $URL  (Flower: http://localhost:5556, Adminer: http://localhost:8082)"
    ;;
  start-real)
    mkdir -p loadtest_media
    domain=$(grep -E '^PUBLIC_BASE_URL=' .env | cut -d= -f2-)
    [ -n "$domain" ] || { echo ".env da PUBLIC_BASE_URL yo'q"; exit 1; }
    echo "Sinov bazasi tozalanadi (fake tokenli userlar real Instagram'ga yaroqsiz so'rov yubormasin)..."
    "${LT[@]}" --profile real down -v
    rm -f loadtest_media/loadtest_tokens.txt   # root yaratgan fayl (papka bizniki — o'chirsa bo'ladi)
    echo "Asosiy saytning ngrok'i to'xtatiladi (domen bitta)..."
    docker compose stop ngrok
    LT_INSTAGRAM_MODE=real LT_PUBLIC_BASE_URL="$domain" "${LT[@]}" --profile real up -d --build
    echo "Kutilmoqda..."; sleep 30
    "${LT[@]}" ps --format '{{.Service}}: {{.Status}}'
    echo "REAL rejim. Brauzerda oching: $domain  (localhost:8080 emas — Instagram shu domenga qaytaradi)"
    echo "Tugagach: ./loadtest.sh stop  (asosiy sayt ngrok'i qayta yoqiladi)"
    ;;
  seed)
    "${LT[@]}" exec -T web python manage.py loadtest seed "${2:-2000}"
    # AI mavzulari bo'lmasa AI qismi sinalmaydi
    "${LT[@]}" exec -T web python manage.py shell -c "
from tracker.models import Topic
for n in ['Brend', 'Aksiya', 'Ijobiy fikr', 'Odobli kontent']: Topic.objects.get_or_create(name=n)
print('mavzular:', Topic.objects.count())"
    ;;
  ui)
    need_locust
    sync_code
    echo "Brauzerda oching: http://localhost:8089  (Host maydoni: $URL)"
    echo "To'g'rilik natijasi: http://localhost:8089/natija   Test tugagach: ./loadtest.sh verify"
    "$LOCUST" -f locustfile.py -H "$URL"
    ;;
  run)
    need_locust
    users="${2:-300}"; time="${3:-4m}"; mkdir -p loadtest_natija
    out="loadtest_natija/$(date +%Y%m%d_%H%M)_${users}u"
    "$LOCUST" -f locustfile.py -H "$URL" --headless -u "$users" -r 20 -t "$time" --only-summary \
      --csv "$out" --html "$out.html" 2>&1 | tail -n 40
    echo; echo "Batafsil: $out.html (brauzerda oching), $out""_stats.csv"
    ;;
  test)
    need_locust
    users="${2:-300}"; time="${3:-5m}"; mkdir -p loadtest_natija
    out="loadtest_natija/$(date +%Y%m%d_%H%M)_${users}u"
    # spawn rate: login parolni tekshiradi (og'ir) — hamma birdaniga kirsa server tiqilib qoladi
    sync_code
    "${LT[@]}" exec -T web python manage.py loadtest reset-calls
    "$LOCUST" -f locustfile.py -H "$URL" --headless -u "$users" -r "${4:-10}" -t "$time" --only-summary \
      --csv "$out" --html "$out.html" 2>&1 | grep -v '^\s*$' | tail -n 60
    echo; echo "Celery navbati tugashi uchun 30 soniya kutilmoqda..."; sleep 30
    "${LT[@]}" exec -T $(real_env) web python manage.py loadtest verify
    echo; echo "Batafsil: $out.html (brauzerda oching)"
    ;;
  bitta)
    need_locust
    make_videos
    sync_code
    LT_BITTA=1 "$LOCUST" -f locustfile.py BittaOdam -H "$URL" --headless -u 1 -r 1 -t 20m --only-summary 2>&1 \
      | grep -v '^\s*$' | sed -n '/=== BITTA/,$p'
    "${LT[@]}" exec -T $(real_env) web python manage.py loadtest verify
    ;;
  sigim)
    # NECHTA ODAM bir vaqtda foydalana oladi: bosqichma-bosqich ko'paytirib, sayt sekinlashgan joyni topadi
    need_locust
    steps="${2:-50,100,200,300,500}"; mkdir -p loadtest_natija
    out="loadtest_natija/$(date +%Y%m%d_%H%M)_sigim"
    free -m | awk 'NR==2 && $7 < 2500 {print "DIQQAT: bo`sh RAM " $7 " MB — kompyuter qotishi mumkin. Avval: docker compose stop"}'
    sync_code
    "${LT[@]}" exec -T web python manage.py loadtest reset-calls
    LT_STEPS="$steps" LT_STEP_SECONDS="${3:-120}" "$LOCUST" -f locustfile.py -H "$URL" --headless --only-summary \
      --csv "$out" --html "$out.html" 2>&1 | grep -v '^\s*$' | sed -n "/sig'im\]\|=== TO/,\$p"
    echo; echo "Batafsil: $out.html"
    ;;
  video)
    # ASOSIY SAVOL: akkaunt ulab O'Z VIDEOSINI yuklash — nechta video, qancha vaqtda, nechta token
    need_locust
    users="${2:-20}"; per="${3:-2}"; mkdir -p loadtest_natija
    out="loadtest_natija/$(date +%Y%m%d_%H%M)_video_${users}x${per}"
    make_videos
    sync_code
    "${LT[@]}" exec -T web python manage.py loadtest reset-calls
    echo "$users odam x $per video: ro'yxat -> Instagram ulash -> fayl yuklash -> Instagram -> AI (hammasi tugaguncha)"
    LT_VIDEO_ONLY=1 LT_VIDEOS_PER_USER="$per" "$LOCUST" -f locustfile.py VideoYuklovchi -H "$URL" --headless \
      -u "$users" -r 2 -t "${4:-40m}" --only-summary --csv "$out" --html "$out.html" 2>&1 \
      | grep -v '^\s*$' | sed -n '/TOGRILIK\|=== TO/,$p'
    "${LT[@]}" exec -T $(real_env) web python manage.py loadtest verify
    echo; echo "Batafsil: $out.html"
    ;;
  verify)
    sync_code
    "${LT[@]}" exec -T $(real_env) web python manage.py loadtest verify
    ;;
  report)
    "${LT[@]}" exec -T web python manage.py loadtest report
    ;;
  checks)
    "${LT[@]}" exec -T web python manage.py shell -c "
from tracker.models import Post; from django.utils import timezone
print('tekshiruvga qo\'yildi:', Post.objects.filter(status='published').update(next_check_at=timezone.now()))"
    start=$(date +%s)
    for _ in $(seq 1 24); do
      sleep 5
      n=$("${LT[@]}" exec -T web python manage.py shell -c "
from tracker.models import Post; from django.utils import timezone; from datetime import timedelta
print(Post.objects.filter(last_checked_at__gte=timezone.now() - timedelta(seconds=$(( $(date +%s) - start + 5 )))).count())" | tail -1)
      echo "$(( $(date +%s) - start ))s: $n ta tekshirildi"
    done
    ;;
  stop)
    # "${LT[@]}" down -v  # eski
    "${LT[@]}" --profile real down -v
    docker compose start ngrok 2>/dev/null || true   # start-real to'xtatgan bo'lsa
    echo "Sinov stack'i o'chirildi. loadtest_media/ papkasini qo'lda o'chirishingiz mumkin (root fayllar uchun sudo)."
    echo "Asosiy saytni yoqish: docker compose up -d"
    ;;
  *)
    sed -n '2,26p' "$0"
    ;;
esac
