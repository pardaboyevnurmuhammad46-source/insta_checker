# InstaChecker — qo'llanma

Oxirgi yangilanish: 2026-11-26. Raqamlar shu kompyuterda (12 yadro, 7 GB RAM) o'lchangan.

---

## 1. Tizim qanday tuzilgan

```
Brauzer / telefon ──► ngrok ──► nginx (80) ──┬─► React sayt (frontend/)        /login, /dashboard, /admin, /l/<token>
                                             ├─► Django API (web:8000)         /api/...  /oauth/callback/  /django-admin/
                                             └─► /media/  (videolar, Instagram shu yerdan yuklab oladi)
Django ──► PostgreSQL (db)      — hamma ma'lumot
Django ──► Redis (redis)        — Celery navbati + kesh (login cheklovi, API limiti)
Celery:
  worker-publish (16 thread)    — Instagram'ga joylash
  worker-checks  (16 thread)    — ko'rish/like statistikasi, sovg'a, token yangilash
  worker-ai      (1 protsess)   — video tayyorlash (ffmpeg) + Whisper (nutq→matn) + Claude (mavzu %)
  beat                          — har daqiqada "tekshiriladigan post bormi?"
Adminer (127.0.0.1:8081)        — bazani brauzerda ko'rish
Flower  (127.0.0.1:5555)        — Celery paneli
```

| Buyruq | Nima qiladi |
|---|---|
| `docker compose up -d --build` | hammasini ishga tushirish / kod o'zgarsa qayta qurish |
| `docker compose ps` | qaysi konteyner ishlayapti |
| `docker compose logs -f web` | sayt loglari (DEBUG=False — xatolar faqat shu yerda) |
| `docker compose logs -f worker-ai` | AI tekshiruv loglari |
| `docker compose restart` | qayta ishga tushirish |
| `docker compose down` | to'xtatish (ma'lumot saqlanadi) |
| `docker compose logs ngrok` | tashqi manzil (ngrok endi Docker ichida, o'zi ishga tushadi; panel http://localhost:4040) |
| `ls backups/` | kunlik zaxira nusxalar |

---

## 2. Limitlar va sig'im (savollaringizga javob)

### 2.1. Bitta odam nechta video qo'ya oladi?

| Cheklov | Qiymat | Qayerda o'zgartiriladi |
|---|---|---|
| Ikki video orasida | **5 daqiqa** → soatiga **12 ta** | `.env` `POST_COOLDOWN_SECONDS=300` |
| 24 soatda (sayt orqali) | **25 ta** | `.env` `MAX_POSTS_PER_USER_PER_DAY=25` |
| Instagram'ning o'z limiti | har akkauntga 24 soatda cheklangan (Meta belgilaydi) | o'zgartirib bo'lmaydi — kod har joylashda `content_publishing_limit` API'dan tekshiradi, tugasa 1 soatdan keyin qayta urinadi |
| Instagram'dan qo'shish (o'zi joylagan Reels) | cheklovsiz, faqat o'z videolari, bittasi bir marta | — |
| Admin bergan link | 1 link = 1 video | — |

### 2.2. Sayt (server) qancha yuklamaga bardosh beradi — o'lchangan

Yuklama sinovi: **300 ta bir vaqtdagi foydalanuvchi, 4 daqiqa** (ro'yxatdan o'tish, Instagram ulash, video joylash,
link orqali joylash, kabinet, admin panel — haqiqiy foydalanish kabi aralash).

| Ko'rsatkich | Natija |
|---|---|
| Jami so'rov | 27 673 (≈115 so'rov/soniya) |
| Xatolar | **0** |
| Javob vaqti | p50 = 26 ms, p95 = 88 ms, p99 = 1,1 s |
| Login / ro'yxatdan o'tish | ~0,7 s (parol xeshlash ataylab sekin — xavfsizlik) |
| Video joylash (server tomoni) | **~356 post/daqiqa** (≈21 000/soat) |
| Linkdan Instagram'gacha | o'rtacha 24 s (15 s — Instagram videoni qayta ishlashini kutish) |
| Statistika tekshiruvi | 1 822 post ~13 soniyada |

**Xulosa:** server 300 ta bir vaqtdagi faol foydalanuvchini bemalol ko'taradi. Eng zaif joy — **RAM** (kompyuterda
7 GB, boshqa dasturlar ~4 GB band qiladi). Haqiqiy chegara Instagram'ning tezligi va limitlari, server emas.

### 2.3. Statistika: nechta odamning videosini kuzata oladi?

- Har post tekshiriladi: dastlabki 2 kun — **soatda 1 marta**, 2–14 kun — 6 soatda, 14–60 kun — kuniga, keyin haftada.
- Bitta userning hamma postlari **bitta so'rov** bilan olinadi (har user o'z tokeni bilan — Instagram limiti har userga alohida).
- `worker-checks` 16 thread: real Instagram'da bitta so'rov ~0,5–1 s → **daqiqasiga ~1 000–2 000 user**, soatiga ~60 000+.
- Instagram limitining 80% ga yetilsa kod o'zi sekinlashadi (+1 soat).

### 2.4. AI qancha video tekshira oladi?

| Bosqich | Vaqt (1 worker) |
|---|---|
| Whisper (nutq→matn), 30 s video | 6,2 s |
| Whisper, 60 s video | 8,8 s |
| Claude (mavzu %) | ~3–8 s (kalit to'g'ri bo'lgach o'lchang) |
| **Jami** | **soatiga ~250–400 video**, kuniga ~6 000–9 000 |

Ko'paytirish: `.env` `AI_CONCURRENCY=2` (har worker ~500 MB RAM). Umumiy video nutqi **bir marta** matnga aylantiriladi.
Claude narxi: `claude-opus-5-5` da bitta video ≈ $0,01; `CLAUDE_MODEL=claude-haiku-5-5` — ~40 baravar arzon.

---

## 3. Yuklama sinovi (Locust) — qanday qilinadi

Sinov **alohida stack'da** (fake rejim, o'z bazasi, `loadtest_media/` papkasi) — haqiqiy saytga va Instagram'ga tegmaydi.
RAM kam bo'lsa avval asosiy saytni to'xtating: `docker compose stop`.

```bash
# 1) sinov stack'i
HTTP_PORT=8080 FLOWER_PORT=5556 DB_HOST_PORT=5434 ADMINER_PORT=8082 \
  docker compose -p insta_lt -f docker-compose.yml -f docker-compose.loadtest.yml up -d --build
# 2) 2000 ta user + link + lt_admin (parol: parol123)
docker compose -p insta_lt -f docker-compose.yml -f docker-compose.loadtest.yml exec web python manage.py loadtest seed 2000
# 3) sinov: grafikli panel http://localhost:8089  yoki panelsiz:
venv/bin/locust -f locustfile.py -H http://localhost:8080 --headless -u 300 -r 20 -t 4m --csv natija
# 4) fon jarayonlari hisoboti (joylash tezligi, AI, statistika)
docker compose -p insta_lt -f docker-compose.yml -f docker-compose.loadtest.yml exec web python manage.py loadtest report
# 5) hammasini o'chirish
docker compose -p insta_lt -f docker-compose.yml -f docker-compose.loadtest.yml down -v
docker compose up -d     # asosiy saytni qayta yoqish
```

### 3.0a. Eng oxirgi o'zgarishlar (2026-11-26 tun)

* **Ko'rgan odamlar (reach), ulashish (shares), saqlash (saved)** qo'shildi: bazada (`tracker_post`, `tracker_poststat`,
  migratsiya `0005`), Instagram'dan olinadi (`/me/media` insights), saytda — bosh sahifa, videolar ro'yxati,
  video sahifasi, grafik, admin. `views` = necha marta ko'rilgan, `reach` = nechta ALOHIDA odam ko'rgan.
* **`./loadtest.sh bitta`** — bitta odamning butun yo'li, har qadam ✅/❌ (yengil, kompyuterni qiynamaydi):
  ro'yxat → Instagram ulash → obunachilar → o'z videosi → Instagram'da chiqdi → statistika (6 ta son) → grafik →
  Instagram'dagi videoni qo'shish → uning statistikasi → bosh sahifa jami → xavfsizlik → AI → sovg'alar.
* `locustfile.py` oddiy uslubda qayta yozildi (oddiy metodlar, `if`/`for`, o'zbekcha nomlar). Xatolar Locust
  jadvalida **XATO** turi bilan chiqadi.
* Eski fayllar bitta papkada: **`eski/`** (eski locustfile'lar, `.env` nusxasi, qo'lda olingan baza zaxirasi).
  Ular endi Docker image'ga tushmaydi (`.dockerignore`) — avval `.env` nusxasi parollari bilan image ichida edi.
* `./loadtest.sh` kod nusxalagandan keyin migratsiyani ham qiladi (avval yangi ustun bo'lsa workerlar yiqilardi).

### 3.0. Yangi Locust (2026-11-26 kechqurun) — nima o'zgardi

`locustfile.py` qaytadan yozildi (oldingilari: `eski/` papkasida). Endi loyihaning **hamma vazifasi** sinaladi:

| Vazifa | Locust'da kim | Nima tekshiriladi |
|---|---|---|
| Ro'yxat + Instagram ulash | YangiOdam | ulandi, **obunachilar** soni ko'rindi (0 emas), bosh sahifadagi bilan bir xil |
| Saytdan video joylash | Kabinet, VideoYuklovchi | Instagram'da chiqdimi, qancha vaqtda, post o'z egasidami |
| Instagram'ga o'zi qo'ygan videoni qo'shish | Kabinet.instagram_import | qo'shildi, `source=instagram`, ikki marta qo'shilmaydi |
| **Ko'rish, like, komment** | har video javobi | fake Instagram qoidasi: like = ko'rish÷10, komment = ko'rish÷50 — boshqa son chiqsa xato; ko'rishlar kamaymaydi; grafik oxiri = hozirgi son; bosh sahifa jami ≥ postlar yig'indisi |
| **Nechta odam sig'adi** | `./loadtest.sh sigim` | 50→100→200→300→500 odam, har bosqich 2 daqiqa; 95% javob > 2 s yoki xato > 1% bo'lsa to'xtaydi va "sayt N odamni ko'taradi" deb yozadi |

Sinov stack'ida statistika joylangandan **60 s** keyin olinadi (`FIRST_CHECK_SECONDS`, haqiqiy saytda 3600 = 1 soat),
shuning uchun 5 daqiqalik testda ham like/komment/ko'rish tekshiriladi. `./loadtest.sh verify` endi STATISTIKA bo'limini
ham chiqaradi (obunachilar bazada to'g'rimi, like/komment mosmi, grafik, sovg'a chegarasi).

```bash
./loadtest.sh test 300 5m          # umumiy: tezlik + to'g'rilik + bazadagi tekshiruv
./loadtest.sh sigim                # nechta odam sig'adi (50,100,200,300,500)
./loadtest.sh sigim 100,200,400 90 # o'z bosqichlaringiz, har biri 90 s
./loadtest.sh video 20 2           # 20 odam x 2 ta o'z videosi: yuklash -> Instagram -> AI -> statistika
```

Shu sinov paytida tuzatilgan kamchiliklar:

| Kamchilik | Oqibat | Tuzatish |
|---|---|---|
| `loadtest reset-calls` ishlamasdi | `./loadtest.sh test`/`video` shu joyda xato bilan to'xtardi | `tracker/management/commands/loadtest.py` |
| Fake Instagram like/komment'ni ESKI ko'rishdan hisoblardi, obunachilar har safar tasodifiy | statistika to'g'riligini tekshirib bo'lmasdi | `tracker/instagram.py`: aniq qoida (`fake_stats`, `fake_followers`) |
| Statistika birinchi marta 1 soatdan keyin (qat'iy) | sinovda like/ko'rish umuman tekshirilmasdi | `.env` `FIRST_CHECK_SECONDS` |
| Grafik yozuvi va post soni alohida saqlanardi | orasida o'qilsa grafik va son farq qilardi | `check_user_posts` — bitta tranzaksiya |
| Obunachilar bitta vazifada ketma-ket yangilanardi | 10 000 akkaunt ≈ 1,5 soat | har akkaunt alohida vazifa (16 thread parallel) |
| "Instagram'dan qo'shish" ikki marta tez bosilsa | 500 xato | 400 "allaqachon qo'shilgan" |
| "Instagram'dan qo'shish" ro'yxati har ochilishda Instagram API'ga | token limiti tez tugaydi | 60 s kesh |
| Instagram'dan qo'shilgan video saytdan joylashni 5 daqiqa bloklardi | odam video joylay olmasdi | cooldown faqat sayt orqali joylanganlarga |
| Admin "Tizim" sahifasi ~1,2 s | har safar Celery ping'ni kutardi | 60 s kesh |

Avvalgi sinov userlarida obunachilar 0 edi — `./loadtest.sh seed` (yoki `seed 0`) ularni to'g'rilaydi.

### 3.1. Eng oson yo'l (2026-11-26 dan)

```bash
./loadtest.sh start           # sinov stack'i (fake rejim!)  — start-real EMAS
./loadtest.sh seed 2000       # 2000 user: lt_ JUFT -> kabinet, lt_ TOQ -> link orqali
./loadtest.sh test 300 5m     # tezlik + to'g'rilik + bazadagi tekshiruv — bitta buyruq
#   yoki panel: ./loadtest.sh ui -> http://localhost:8089 (Spawn rate: 10), natija: http://localhost:8089/natija
./loadtest.sh verify          # panel bilan sinagandan keyin: bazada har odamning ma'lumoti to'g'rimi
```

**Nima tekshiriladi** (faqat "200 keldimi" emas — har javobning ICHI):
| Savol | Qanday |
|---|---|
| Nechta odam Instagram'ni ulay oladi, qancha vaqtda | YangiOdam: ro'yxat → OAuth → `/api/me/` da "ulangan" ko'rinishi; bazada ham tekshiriladi |
| Har odam faqat o'z ma'lumotini ko'radimi | `/api/me/`, videolar, sovg'alar — har elementning egasi tekshiriladi |
| Begona videoni URL o'zgartirib ochib bo'ladimi | boshqa odamning post id'si bilan so'rov — 404 bo'lishi shart |
| Sonlar to'g'rimi | "Videolarim" soni = odam yaratgan postlar soni |
| 1 so'rov = 1 post (ikkilanmaydimi) | bazadagi postlar Locust yuborgan so'rovlar bilan solishtiriladi (`verify`) |
| Bitta link = bitta post, link egasi to'g'rimi | LinkOdam + `verify` |
| Joylash oxirigacha yetadimi, qancha vaqtda | post holati 4 s da kuzatiladi (frontend kabi) |

Locust endi **brauzer kabi** so'rov yuboradi (Chrome'da o'lchangan): sahifaga o'tish = 1 so'rov, har 30 s da
`/api/me/` + ochiq sahifa. Eski fayl (bir harakatda 2–3 so'rov, ikkilangan nomlar): `eski/locustfile_eski.py`.

**Natijalar (2026-11-26, fake rejim, shu kompyuter, ikkala stack yoqiq):**
| Odam | So'rov | Xato | Median | 95% | Instagram ulandi | Post yaratildi / bazada to'g'ri |
|---|---|---|---|---|---|---|
| 60 | 1 327 | 0 | 15 ms | 59 ms | 13 / 13 | 81 / 81 |
| 300 | 13 624 | 0 | 14 ms | 36 ms | 66 / 66 | 907 / 907 |
| 1000 | 40 040 | 0 | 16 ms | 130 ms | 222 / 222 | 2 707 / 2 707 |

Muhim: **Spawn rate 10** dan oshmasin. Login parolni tekshiradi (~0,3 s protsessor) — 1000 odam birdaniga
kirsa (spawn rate 100+) server tiqilib, javoblar 15–40 s bo'ladi (avvalgi sinovda shunday bo'lgan).
Joylash vaqti (fake): o'rtacha ~25 s, 95% ~55 s. Sinov stack'ida Claude kaliti yo'q — AI holati `failed`
bo'lishi normal (sovg'a oqimi bu yerda sinalmaydi, u unit testlarda: `python manage.py test tracker`, 31 ta).

Eski stsenariylar (`eski/locustfile_eski.py`): **NewUser** (ro'yxat→Instagram→video→Instagram'dan import), **LinkVisitor**
(link→caption→joylash), **ActiveUser** (kabinet, videolar, sovg'alar), **Admin** (panel, userlar, AI, tizim).

### Sinovda topilgan va tuzatilgan muammolar

| Muammo | Oqibat | Tuzatish |
|---|---|---|
| Celery workerlar prefork: 12 protsess × Django | ~1,5 GB RAM, swap to'ldi, sayt 6 daqiqa qotdi (86 ta 504) | `--pool threads` (IO ishi) — 1,5 GB → 270 MB |
| Nutqsiz videoda transkripsiya `''` — "qilinmagan" deb hisoblanib har post uchun qayta | AI navbatida 1 068 vazifa, CPU 100% | `Video.transcribed_at` belgisi |
| Redis javob bermasa so'rov cheksiz kutadi | gunicorn thread'lari band bo'lib qoladi | Redis/Celery timeout'lar (3–10 s) |
| O'girilgan video `0600` huquq bilan | nginx va Instagram o'qiy olmasdi | `chmod 644` |

Natija: xato 86 → 0, eng sekin so'rov 368 s → 6,6 s, so'rovlar +40%.

---

## 4. Baza (PostgreSQL)

### 4.1. Django bazaga qanday ulanadi
`config/settings.py` → `DATABASES`: `.env` dagi `DB_NAME`, `DB_USER`, `DB_PASSWORD`; Docker ichida host = **`db`**
(docker-compose'da qat'iy, `.env` dagi `DB_HOST=localhost` e'tiborga olinmaydi). Ulanishlar 60 s qayta ishlatiladi
(`CONN_MAX_AGE`). Jadvallar migratsiyalar bilan yaratiladi (`tracker/migrations/`), `web` har ishga tushganda `migrate` qiladi.

### 4.2. Bazani ko'rish

| Usul | Qanday |
|---|---|
| **Adminer (brauzer)** | http://localhost:8081 → Tizim: PostgreSQL, Server: `db`, foydalanuvchi/parol/baza: `.env` dagi `DB_USER`/`DB_PASSWORD`/`DB_NAME` |
| **DBeaver / pgAdmin** | Host `127.0.0.1`, port **5433** (5432 ni kompyuterdagi lokal PostgreSQL egallagan), qolgani `.env` dan |
| **Terminal** | `docker compose exec db psql -U postgres -d ig_tracker_new` |
| **Django admin** | http://localhost/django-admin/ |

Tashqaridan (ngrok orqali) baza, Adminer va Flower **ochilmaydi** — faqat shu kompyuterdan.

### 4.3. Jadvallar va ularga nima yoziladi

| Jadval | Nima | Qachon yoziladi |
|---|---|---|
| `auth_user` | userlar (parol xeshlangan), `is_staff`=admin, `is_active`=bloklanmagan, `last_login` | ro'yxatdan o'tish, admin user qo'shishi, har login |
| `tracker_userprofile` | rol, telefon, telegram_chat_id | user yaratilganda |
| `tracker_instagramaccount` | Instagram akkaunt, **token shifrlangan** (TOKEN_ENCRYPTION_KEY), obunachilar, rasm | Instagram ulanganda; har kuni token va obunachilar yangilanadi |
| `tracker_video` | video fayllar (`media/videos/`): umumiy (`owner_id` bo'sh) yoki user'niki; `status`, `transcript` | yuklanganda; Celery tayyorlagach `ready`, nutq matni |
| `tracker_uniquelink` | linklar: token, muddat, `used_at`, caption | admin user qo'shganda / link qayta yaratganda; ochilib joylanganda `used_at` |
| `tracker_post` | **asosiy jadval**: holat, Instagram ID va havola, views/likes/comments, AI natijasi, keyingi tekshiruv vaqti | joylashda; har tekshiruvda statistika; AI tugagach `ai_*` |
| `tracker_poststat` | statistika tarixi (grafik uchun) | har tekshiruvda, faqat raqamlar o'zgarsa |
| `tracker_prize` | sovg'alar (post × bosqich, ikki marta berilmaydi), `notified_at` = yuborildi | ko'rishlar bosqichga yetganda |
| `tracker_topic` | AI mavzulari va minimal % | admin panel → AI tekshiruv |
| `tracker_aiconfig` | majburiy caption so'zlari, AI ko'rsatmasi | admin panel → AI tekshiruv |
| `django_session`, `django_admin_log` | Django admin sessiyalari va o'zgarishlar tarixi | django-admin'ga kirilganda |

`tracker_post.status`: `preparing` (video tayyorlanmoqda) → `pending` (navbatda) → `processing` (Instagram qayta ishlamoqda)
→ `published` / `failed`; keyin o'chirilsa `deleted`. `ai_status`: `pending` → `running` → `done` / `failed` / `off`.

### 4.4. Foydali SQL so'rovlar (Adminer → "SQL command" yoki psql)

```sql
-- Bugun nechta video joylandi, nechta user ro'yxatdan o'tdi
SELECT count(*) FROM tracker_post WHERE published_at::date = current_date;
SELECT count(*) FROM auth_user WHERE date_joined::date = current_date;

-- Postlar holati bo'yicha
SELECT status, count(*) FROM tracker_post GROUP BY status;

-- Top 10 user ko'rishlar bo'yicha
SELECT u.username, count(p.id) videolar, sum(p.views) korishlar
FROM auth_user u JOIN tracker_post p ON p.user_id = u.id
GROUP BY u.username ORDER BY korishlar DESC LIMIT 10;

-- AI natijalari: o'tmaganlar (admin qarori ustun)
SELECT id, user_id, ai_score, ai_passed, ai_override, caption
FROM tracker_post WHERE coalesce(ai_override, ai_passed) = false;

-- Bitta post AI tafsiloti (mavzular bo'yicha %)
SELECT jsonb_pretty(ai_result::jsonb) FROM tracker_post WHERE id = 1;

-- Xatoga uchragan postlar
SELECT id, status, last_error, ai_error, updated_at FROM tracker_post
WHERE last_error <> '' OR ai_error <> '' ORDER BY updated_at DESC LIMIT 20;

-- Token muddati tugayotgan / qayta ulash kerak Instagram akkauntlar
SELECT username, status, token_expires_at FROM tracker_instagramaccount ORDER BY token_expires_at;

-- Yuborilmagan sovg'alar
SELECT u.username, z.threshold, z.created_at FROM tracker_prize z JOIN auth_user u ON u.id = z.user_id
WHERE z.notified_at IS NULL;

-- Bazaga hozir nechta ulanish bor
SELECT count(*) FROM pg_stat_activity WHERE datname = current_database();
```

**Zaxira nusxa (backup)** — hozir avtomatik yo'q, qo'lda:
```bash
docker compose exec db pg_dump -U postgres ig_tracker_new | gzip > backup_$(date +%F).sql.gz
# tiklash:  gunzip -c backup_XXXX.sql.gz | docker compose exec -T db psql -U postgres ig_tracker_new
```

---

## 5. Kodda nimani qayerda ko'rish mumkin

| Fayl | Nima bor |
|---|---|
| `config/settings.py` | barcha sozlamalar: baza, Redis, Celery navbatlari, limitlar, JWT, AI modeli |
| `config/urls.py` | barcha API manzillari ro'yxati |
| `tracker/models.py` | jadvallar (bo'lim 4.3) |
| `tracker/api.py` | frontend API: login/ro'yxat, link, user kabineti, admin, AI sozlamalari |
| `tracker/views.py` | Instagram OAuth (ulash), Meta callbacklari, `create_post` |
| `tracker/tasks.py` | Celery: `prepare_video`, `publish_post`, `analyze_post`, `check_user_posts`, sovg'a, token |
| `tracker/ai.py` | Whisper (nutq→matn), Claude so'rovi va prompt (`SYSTEM`), o'tdi/o'tmadi qoidasi (`decide`) |
| `tracker/instagram.py` | Instagram Graph API chaqiruvlari (fake rejim ham shu yerda) |
| `tracker/media.py` | ffprobe/ffmpeg: tekshirish, Reels formatiga o'girish |
| `tracker/services.py` | sovg'a bosqichlari, tekshiruv chastotasi |
| `tracker/tests.py` | 35 ta avtomatik test: `docker compose run --rm web python manage.py test tracker` |
| `frontend/src/` | React sayt (sahifalar `pages/`) |
| `locustfile.py`, `docker-compose.loadtest.yml`, `tracker/management/commands/loadtest.py` | yuklama sinovi |
| `bruno/insta-checker/` | Bruno kolleksiyasi |

Kod o'zgartirilganda eski qismlar o'chirilmagan — `# eski:` izohi bilan qoldirilgan.

---

## 6. Bruno

1. Bruno → **Open Collection** → `bruno/insta-checker` papkasini tanlang.
2. O'ng yuqorida environment: **local** (yoki **ngrok**) → **Configure**: `username`/`password` (user), `adminUsername`/`adminPassword` kiriting.
3. Avval **1 Auth → Login (user)** va **Login (admin)** — tokenlar avtomatik `{{token}}` / `{{adminToken}}` ga saqlanadi.
4. Papkalar: `1 Auth`, `2 Link (loginsiz)`, `3 User`, `4 Admin`, `5 AI`, `6 Tizim` — har so'rovda **Docs** yorlig'ida izoh, **Tests** da tekshiruv.
5. ⚠️ `3 User → Publish ...` REAL rejimda **haqiqiy Instagram'ga joylaydi**. `Publish own video` va `Upload common video` da fayl yo'lini o'zgartiring.

Terminaldan (CLI): `npx @usebruno/cli run "4 Admin" --env local` (papka ichida).

---

## 7. `.env` tekshiruvi

| Holat | O'zgaruvchi | Izoh |
|---|---|---|
| ❌ **muhim** | `ANTHROPIC_API_KEY` | qo'yilgan qiymat Anthropic kaliti emas (`sk-ant-api03-…` bilan boshlanishi kerak) — Claude 401 qaytaryapti. https://console.anthropic.com → API Keys |
| ✅ tuzatildi | `DEBUG=False` | eski `True` — ngrok orqali xato sahifalarida kod va sozlamalar ko'rinardi |
| ✅ tuzatildi | `WHISPER_MODEL=small` | `medium` har worker'ga ~1,5 GB RAM — bo'sh RAM yetmaydi |
| ✅ tuzatildi | `POST_COOLDOWN_SECONDS=300`, `MAX_POSTS_PER_USER_PER_DAY=25` | ilgari kodda o'qilmas edi; eski qiymatlar (0 / 1000) spamga yo'l ochardi |
| ✅ ulandi | `PRIZE_MILESTONES` | endi sovg'a bosqichlari shu yerdan (100, 500, 1000, 5000, …) |
| ⚠️ | `INSTAGRAM_ACCESS_TOKEN` | ishlatilmaydi, maxfiy — izohga olindi, kerak bo'lmasa o'chiring |
| ⚠️ | `ALLOWED_HOSTS=*` | ishlaydi, lekin aniq domen yozish xavfsizroq |
| ℹ️ | `INSTAGRAM_*_RATE_LIMIT*`, `DRY_RUN_*`, `SITE_URL`, `INSTAGRAM_UPLOAD_MODE`, `DB_HOST` | kodda ishlatilmaydi (izoh qo'shildi) |

Eski `.env` nusxasi: `.env.bak-20261126` (git'ga tushmaydi).

---

## 8. Kamchiliklar — holati (2026-11-26)

| # | Kamchilik | Holat |
|---|---|---|
| 1 | Claude kaliti noto'g'ri | ⏳ **siz qilasiz** — pastda. Kod endi noto'g'ri kalitni aniq xabar bilan ko'rsatadi (Admin → AI tekshiruv) |
| 2 | RAM kam, bitta konteyner kompyuterni qotirishi mumkin | ✅ har konteynerga xotira chegarasi (`mem_limit`): web 1 GB, AI 1,5 GB, workerlar 512 MB. Oshsa faqat o'sha konteyner qayta ishga tushadi. Docker jami ~1,3 GB |
| 3 | ngrok terminalda — yopilsa sayt o'chadi | ✅ ngrok endi Docker servisi: kompyuter yoqilganda Docker bilan birga o'zi ishga tushadi. Panel: http://localhost:4040 |
| 4 | Zaxira nusxa yo'q | ✅ `backup` servisi: ishga tushganda va har 24 soatda `./backups/` ga, 14 kun saqlanadi. Tiklash tekshirilgan |
| 5 | AI tekshirmagan videoga sovg'a | ✅ sovg'a faqat AI "o'tdi" yoki admin qo'lda o'tkazgan videoga; o'tgan zahoti to'plangan ko'rishlar uchun beriladi (`PRIZE_REQUIRE_AI_PASS`) |
| 6 | Meta ilova Development rejimida | ⏳ **siz qilasiz** — Meta panelida (pastda) |
| 7 | Whisper o'zbekcha aniqligi | ✅ Whisper'ga brend/mavzu nomlari va majburiy so'zlar "ishora" sifatida beriladi — shu so'zlar to'g'ri yoziladi. To'liq yaxshilash: ko'proq RAM'li serverda `WHISPER_MODEL=medium` |
| 8 | Soxta `@demo_73149` akkaunt | ✅ uzildi (user va posti saqlandi) |
| 9 | Tokenlar localStorage'da | ✅ Content-Security-Policy: begona skript yuklanmaydi, ma'lumot tashqi saytga yuborilmaydi (brauzerda sinalgan) + X-Frame-Options, nosniff |

### Siz qilishingiz kerak

**Claude kaliti:** https://console.anthropic.com → API Keys → Create Key → `sk-ant-api03-...` ni `.env` ga
`ANTHROPIC_API_KEY=...` qilib qo'ying → `docker compose up -d`. Tekshirish: Admin → AI tekshiruv (qizil ogohlantirish yo'qoladi).

**Meta Live rejimi** (hamma Instagram akkauntlar ulana olishi uchun):
1. developers.facebook.com → ilovangiz → **App settings → Basic**: Privacy Policy URL
   (`https://library-blanching-knoll.ngrok-free.dev/privacy/`), Data deletion URL (`.../instagram/data-deletion/`),
   ilova ikonkasi, kategoriya to'ldirilgan bo'lsin.
2. **App Review → Permissions**: `instagram_business_basic`, `instagram_business_content_publish`,
   `instagram_business_manage_insights` uchun **Advanced Access** so'rang — har biriga ishlatilishini ko'rsatuvchi
   screencast video va izoh kerak.
3. **Business verification** (kompaniya hujjatlari) talab qilinishi mumkin.
4. Tasdiqlangach yuqoridagi **App Mode** ni **Live** ga o'tkazing.
Shungacha: **App Roles → Roles → Instagram Testers** ga akkaunt qo'shing, egasi Instagram'da taklifni qabul qiladi.

**Muhim:** Meta ngrok bepul domenini ko'rib chiqishda rad etishi mumkin — Live uchun o'z domeningiz bo'lgani ma'qul.

### Hali ham qoladigan cheklovlar
- Sayt shu kompyuterga bog'liq: kompyuter o'chiq bo'lsa sayt ham ishlamaydi (to'liq yechim — VPS).
- Zaxira nusxa shu kompyuterning o'zida (`./backups/`) — vaqti-vaqti bilan boshqa joyga (flesh, bulut) ko'chiring.
