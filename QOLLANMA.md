# Insta Checker: ishlatish qo'llanmasi

## 1. Saytni yoqish va o'chirish

Barcha buyruqlar loyiha papkasida bajariladi:

```bash
cd ~/server_loyxa/python_rojects_8/insta_checker
```

| Vazifa | Buyruq |
|---|---|
| Hammasini yoqish | `make up` |
| Hammasini o'chirish | `make down` |
| Holatini ko'rish | `make status` (barcha qatorlarda `Up` bo'lishi kerak) |
| Sayt sog'lommi? | `curl http://localhost:8080/api/health/` → `"status":"healthy"` |
| Jonli loglar | `make logs` (chiqish: Ctrl+C) |
| Faqat bitta xizmat logi | `docker compose logs -f worker` (yoki `web`, `beat`, `worker_media`, `nginx`, `ngrok`) |
| Python kodi o'zgargach | `make restart` |
| `requirements.txt` yoki `Dockerfile` o'zgargach | `make build && make up` |
| Frontend kodi o'zgargach | `cd frontend && npm run build` (nginx yangi fayllarni darhol oladi) |

`make up` 9 ta xizmatni ishga tushiradi:

| Xizmat | Vazifasi |
|---|---|
| `nginx` | Saytning eshigi (port 8080): frontendni beradi, `/api` so'rovlarini `web` ga uzatadi |
| `web` | Django API: login, panellar, Instagram OAuth |
| `worker` | Fon ishlari: statistika tekshirish va sinxronizatsiya (`stats` navbati, 6 jarayon) |
| `worker_publish` | Faqat Instagram'ga joylash (`publish` navbati, 3 jarayon): statistika band bo'lsa ham joylash kutmaydi |
| `worker_media` | Og'ir ishlar: ffmpeg video konvertatsiya, AI (`video`, `ai` navbatlari) |
| `beat` | Taymer: har 5 daqiqada statistika, har soatda sinxronizatsiya, har kuni 03:00 da token yangilash |
| `db` | PostgreSQL bazasi |
| `redis` | Navbat, kesh, tezlik cheklagichlari |
| `ngrok` | Saytni internetga HTTPS orqali ochadi (Instagram OAuth shuni talab qiladi) |

### Papkalar va fayllar

| Papka / fayl | Ichida nima bor | Kerakmi |
|---|---|---|
| `tracker/` | Asosiy backend: modellar, API (`views.py`), biznes mantiq (`services.py`), Celery (`tasks.py`), Instagram client, AI, testlar, migratsiyalar | ✅ asosiy |
| `config/` | Django sozlamalari, URL'lar, Celery, test runner | ✅ |
| `frontend/` | React kodi (`src/`), build natijasi (`dist/`, uni nginx beradi), `node_modules/` | ✅ |
| `loadtest/` | Yuk testi va benchmark skriptlari, `results/` da natijalar | ✅ |
| `postman/` | Postman API to'plami (`make e2e`). Bruno ham shu faylni import qila oladi | ✅ |
| `docs/API.md` | API hujjati | ✅ |
| `backups/` | Baza zaxiralari (`pg_dump`, git'ga kirmaydi) | ✅ |
| `docker-compose.yml` | Asosiy sayt (real rejim, port 8080) | ✅ |
| `docker-compose.loadtest.yml` | Alohida yuk testi stack'i (mock, port 8090) | ✅ |
| `venv/` | Python muhiti (Django, locust, ruff) | ✅ lokal |
| `media/` | Docker'dan oldingi eski videolar. Docker o'z `media_volume` hajmini ishlatadi | ❌ ishlatilmaydi |
| `vemv/` | Adashib yaratilgan bo'sh virtual muhit | ❌ |
| `static/` | `collectstatic` natijasi, har ishga tushganda qayta yaratiladi | ❌ git'ga kerak emas |
| `natija*.csv`, `locust.log`, `loadtest/A200_*`, `run100_*`, `run200_*` | Eski yuk testlari natijalari | ❌ |

Bruno: loyihada Bruno papkasi yo'q va kerak emas. Bruno kompyuterga alohida o'rnatilgan API sinash dasturi (Postman o'rnini bosadi).

## 2. Manzillar

| Kim | Manzil |
|---|---|
| Hamma uchun kirish | http://localhost:8080/login |
| Internetdan (telefon, boshqa odam) | https://library-blanching-knoll.ngrok-free.dev/login |
| Administrator paneli | `/admin-panel` (login sahifasi admin'ni o'zi shu yerga yo'naltiradi) |
| Foydalanuvchi paneli | `/app` |
| Django admin (texnik) | `/admin/` |
| API hujjati | `docs/API.md` |

## 3. Administrator nima qiladi (`/admin-panel`)

| Bo'lim | Nima uchun |
|---|---|
| **Dashboard** | Umumiy raqamlar: userlar, postlar, ko'rishlar, Instagram xatolari (oxirgi 1 soat), kunlik grafik |
| **Foydalanuvchilar** | User yaratish, parolini tiklash, Instagram ulanganini ko'rish, user tafsilotlari |
| **Videolar** | Brend videosini yuklash. Bittasini **default** qiling, shaxsiy videosi yo'q userlar shuni joylaydi |
| **Postlar (Reels)** | Barcha joylangan Reels: views, like, holat, AI natijasi. CSV eksport. AI'ni qayta tekshirish |
| **Unikal linklar** | Har bir joylash uchun alohida havola |
| **Sovrinlar** | Marraga (500 / 1000 / 5000 / 10k / 50k / 100k ko'rish) yetgan postlar |
| **Ma'lumot o'chirish** | Meta talab qiladigan "ma'lumotlarimni o'chiring" so'rovlari |

Kampaniyani boshlash tartibi:
1. **Videolar** → video yuklang (`.mp4`, 3–90 soniya, 100 MB gacha). Status `ready` bo'lishini kuting (gorizontal video avtomatik 9:16 ga o'tkaziladi).
2. Videoni **default** qiling.
3. **Foydalanuvchilar** → user yarating, yoki userlar `/login` sahifasida o'zlari ro'yxatdan o'tadi.

## 4. Foydalanuvchi nima qiladi (`/app`)

1. `/login` → kiradi (yoki "Ro'yxatdan o'tish").
2. **Mening videom** → **Instagram'ni ulash** → Instagram sahifasiga o'tadi → ruxsat beradi → saytga qaytadi.
   - Akkaunt **Business yoki Creator** bo'lishi shart. Personal akkauntga Reels joylab bo'lmaydi.
   - Meta ilovasi Development rejimida bo'lsa, akkaunt Meta'da **tester** qilib qo'shilgan bo'lishi kerak.
3. Xohlasa o'z videosini yuklaydi, aks holda admin'ning default videosi ishlatiladi.
4. **Joylash** tugmasi → bosqichlar jonli ko'rinadi (tayyorgarlik → Meta qayta ishlashi → nashr), odatda 30 soniyadan 2 daqiqagacha.
5. **Postlarim** → views, like, izohlar va grafik. **Sovrinlarim** → olingan sovrinlar. **Bosh sahifa** → xabarlar.

Statistika qancha tez yangilanadi:

| Post | Tekshiruv oralig'i |
|---|---|
| Sovringa 80% yaqin | 15 daqiqa |
| Birinchi 24 soat | 30 daqiqa |
| 1–7 kun | 3 soat |
| 7–30 kun | 12 soat |
| 30 kundan eski yoki 5000+ ko'rish | kuniga 1 marta |

## 5. Foydali buyruqlar

```bash
make check-ig                                                   # INSTAGRAM_ACCESS_TOKEN ishlayaptimi
make connect <user>                                             # userga Instagram ulash havolasi
docker compose exec web python manage.py make_link <user>      # joylash havolasi
docker compose exec web python manage.py createsuperuser       # yangi admin
docker compose exec web python manage.py changepassword admin  # admin parolini almashtirish
make test                                                       # avtomatik testlar (237 ta)
make lint                                                       # kod xatolarini qidirish (ruff)
```

## 6. Yuk testi (Locust) va benchmark

Yuk testi **alohida stack'da** ishlaydi (`docker-compose.loadtest.yml`): o'z PostgreSQL, Redis, worker va beat'i bor, sayt http://localhost:8090, mock rejim. **Asosiy sayt (8080) real rejimda ishlashda davom etadi**, uning `.env` fayli va bazasiga tegilmaydi.

```bash
make loadtest-quick   # 20 user, 1 daqiqa: sinov uchun
make loadtest         # 100 → 300 → 600 → 1000 user, har biri 5 daqiqa (~30 daqiqa)
make benchmark-stats  # statistika tekshiruvi: 100k post, API kechikishi 0,3-0,5 s, beat yoqilgan
make loadtest-up      # test stack'ini qo'lda yoqish (http://localhost:8090, admin / admin123)
make loadtest-down    # test stack'ini bazasi bilan birga o'chirish
```

`make loadtest` o'zi bajaradi: test stack'ini yoqadi, 1000 ta test akkaunt (`loadtest1..1000`, parol `loadtest123`), admin va haqiqiy 9:16 default videoni yaratadi, bosqichlarni o'tkazadi va oxirida stack'ni to'xtatadi (`KEEP=1` bo'lsa yoqiq qoladi).

Ikkala stack bitta serverda ishlagani uchun test paytida asosiy sayt biroz sekinlashishi mumkin (CPU umumiy).

Natijalar: `loadtest/results/<vaqt>/`
- `natija<N>_stats.csv`: har bir endpoint uchun javob vaqti (median, 95%, 99%)
- `publish_queue_<N>.csv`: navbat holati, har 10 soniyada
- `resources_<N>.txt`: konteynerlarning RAM va CPU yuklamasi
- `bench_stats_<vaqt>/report.txt`: statistika benchmark'i va 1 million post uchun hisob

Baho qoidasi: har bir endpointda xato 0 ta, 95% < 500 ms, 99% < 1 soniya. Bu shart birinchi buzilgan userlar soni saytning chegarasi hisoblanadi.

### Oxirgi o'lchov natijasi (2026-11-26, 12 yadro / 6,9 GB server, mock rejim)

| Bir vaqtda user | RPS | Xato | Panel sahifalari: median / 95% | Joylash (daqiqasiga) | Navbatda qoldi | Baho |
|---|---|---|---|---|---|---|
| 100 | 28 | 0 | 17 ms / 23 ms | 57 | 0 | ✅ (publish endpointlaridan tashqari) |
| 300 | 82 | 0 | 20 ms / 36 ms (99%: 1,5–2,2 s) | 180 | 0 | ⚠️ 95% yaxshi, 99% oshdi |
| 600 | 149 | 0 | 32 ms / ~1,1 s | 269 | 150 | ❌ chegara |
| 1000 | 145 | 0 | 1,4 s / 11 s | 264 | 214 | ❌ haddan tashqari yuklangan |

Xulosalar:
- **Bu serverda chegara: ~300 ta bir vaqtda faol user.** 600 da sahifalar 1 soniyagacha sekinlashadi, 1000 da 11 soniyagacha. Butun test davomida birorta ham 500 xato yoki uzilish bo'lmadi: tizim yiqilmaydi, faqat sekinlashadi.
- **Maksimal o'tkazuvchanlik ~150 so'rov/soniya.** 600 dan keyin RPS o'smaydi, chunki `web` 12 yadroning hammasini band qiladi (CPU ~1180%). Locust ham shu serverda ishlagani uchun real chegara biroz yuqoriroq bo'lishi mumkin.
- **Login eng og'ir amal** (parol hash'i CPU talab qiladi): 300 userda 2,2 s, 1000 da 17 s. 99% dagi sakrashlar test boshidagi "hamma birdan kiradi" paytiga to'g'ri keladi.
- **Joylash quvvati daqiqasiga ~265 post** (soatiga ~16 000). Bu mock rejimdagi o'lchov, haqiqiy Instagram sekinroq. 600+ userda navbat to'plana boshlaydi.
- **`publish-status` va `publish` 100 userda ham sekin** (95% ~0,8–0,9 s): ular so'rov ichida Instagram'dan kunlik limitni sinxron kutadi. Tuzatish: limitni fon vazifasiga o'tkazish yoki faqat keshdan o'qish.
- **`/api/admin/summary/` og'ir:** 100 userda ham median 290 ms (har safar katta agregatsiya hisoblanadi).
- RAM muammo emas: eng yuqori qiymatlar web 456 MB, worker 488 MB, db 107 MB.

Bu natija eski usulda o'lchangan (asosiy stack mock'ga o'tkazilgan edi) va publish/summary tuzatishlaridan oldin. Yangi usulda qisqa sinov (20 user): `publish-status` 95% 910 → 39 ms, `publish` 1000 → 170 ms, `admin/summary` median 290 → 13 ms.

### Statistika benchmark'i (2026-11-27, `make benchmark-stats`)

100 000 post (20 000 akkaunt × 5), mock API kechikishi 0,3–0,5 s, beat yoqilgan, worker concurrency 6, 40 daqiqa:

| Ko'rsatkich | Natija |
|---|---|
| Tekshirildi | 27 000 post, xato 0, noto'g'ri `deleted` 0 |
| Barqaror tezlik | **~41 500 post/soat** (11,5 post/s) |
| API chaqiruvi | post boshiga 1,31 (1 ta insights + user boshiga 1 ta media ro'yxati) |
| Worker CPU | ~10%: worker'lar API javobini kutib turadi, CPU bo'sh |

**1 million post uchun hisob** (yosh taqsimoti: 5% < 24 soat, 15% 1–7 kun, 30% 7–30 kun, 50% > 30 kun):
- Kerak: **~196 000 tekshiruv/soat** (yangi postlar har 30 daqiqada tekshirilgani uchun eng ko'p shular talab qiladi).
- Hozirgi quvvat: 41 500/soat, ya'ni **4,7 baravar kam**. 1M postni bir marta aylanib chiqish ~24 soat oladi.
- Yechim: tekshiruv I/O kutish bilan cheklangan, CPU bilan emas. `stats` worker'ini `-P gevent --concurrency 50` bilan ishga tushirish (yoki concurrency'ni ~30 ga ko'tarish) kerakli quvvatni beradi. Bu taxmin, gevent bilan alohida o'lchash kerak.

## 7. Muammo bo'lsa

| Belgi | Nima qilish kerak |
|---|---|
| Sayt ochilmaydi / 502 | `make status`. `web` ishlamayotgan bo'lsa: `docker compose logs web --tail 50` |
| Joylash "navbatda" qotib qoladi | `docker compose logs worker --tail 50`: worker ishlayaptimi? |
| Video `processing` dan chiqmaydi | `docker compose logs worker_media --tail 50` (ffmpeg xatosi) |
| Instagram ulanmaydi | ngrok ishlayaptimi: `curl https://library-blanching-knoll.ngrok-free.dev/api/health/`. Akkaunt Meta'da tester qilib qo'shilganmi? |
| "Token yaroqsiz" | User Instagram'ni qayta ulashi kerak (token 60 kun amal qiladi, har kuni 03:00 da avtomatik yangilanadi) |
| Statistika yangilanmaydi | `docker compose logs beat --tail 20`: beat ishlayaptimi? |
| Login "Too many requests" (429) | Bir IP'dan daqiqasiga 10 tadan ortiq urinish bo'lgan. 1 daqiqa kuting |
