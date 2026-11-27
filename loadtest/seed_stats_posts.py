"""
Statistika benchmark'i uchun ma'lumot: BENCH_POSTS ta post (standart 100 000), BENCH_POSTS_PER_USER tadan.
Faqat yuk testi stack'ida ishlaydi (docker-compose.loadtest.yml).

    docker compose -f docker-compose.loadtest.yml exec -T web python manage.py shell < loadtest/seed_stats_posts.py

- Postlar yoshi real kampaniyadagidek taqsimlanadi (calculate_next_check oraliqlari shunga bog'liq):
  5% < 24 soat, 15% 1-7 kun, 30% 7-30 kun, 50% > 30 kun. Bitta userning postlari bir xil yoshda.
- Hammasi darhol tekshiruvga tayyor (next_check_at = hozir): benchmark birinchi to'liq aylanishni o'lchaydi.
- Tokenlar 'dry_run_tok_bench_' bilan boshlanadi: mock client to'liq yo'ldan o'tadi
  (list_recent_media + har post uchun insights, har biri DRY_RUN_API_DELAY kechikishi bilan).
- Har token uchun media ro'yxati Redis'ga yoziladi: real hayotdagidek postlar /me/media da topiladi.
"""
import json
import os
import time
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone

from tracker.instagram_errors import get_redis_client
from tracker.models import UNIQUE_CODE_ALPHABET, InstagramUser, Post, UniqueLink

if not settings.INSTAGRAM_DRY_RUN or not settings.LOADTEST_ALLOW_MOCK:
    raise SystemExit("XATO: bu yuk testi stack'i emas. Asosiy bazaga benchmark ma'lumoti yozilmaydi.")

TOTAL = int(os.getenv('BENCH_POSTS', '100000'))
PER_USER = int(os.getenv('BENCH_POSTS_PER_USER', '5'))
N_USERS = TOTAL // PER_USER
AGE_BUCKETS = [  # (ulush, minimal yosh, maksimal yosh)
    (0.05, timedelta(hours=1), timedelta(hours=23)),
    (0.15, timedelta(days=1, hours=1), timedelta(days=6)),
    (0.30, timedelta(days=8), timedelta(days=29)),
    (0.50, timedelta(days=31), timedelta(days=90)),
]
t0 = time.time()
now = timezone.now()

# 1. Oldingi benchmark ma'lumotini tozalash (CASCADE: link, post, stat, prize, notification)
old = InstagramUser.objects.filter(name__startswith='bench')
print(f"Eski benchmark akkauntlari o'chirilmoqda: {old.count()}")
old.delete()

# 2. Akkauntlar
users = [
    InstagramUser(name=f'bench{i}', ig_user_id=f'1785{i:010d}', access_token=f'dry_run_tok_bench_{i}',
                  status='connected', token_expires_at=now + timedelta(days=60))
    for i in range(N_USERS)
]
InstagramUser.objects.bulk_create(users, batch_size=2000)
users = list(InstagramUser.objects.filter(name__startswith='bench').order_by('id'))
print(f"Akkauntlar: {len(users)} ({time.time() - t0:.0f} s)")


def code_for(n: int) -> str:
    """Deterministik 6 belgili kod (tasodifiy kodlar 100k da to'qnashadi)."""
    base = len(UNIQUE_CODE_ALPHABET)
    s = ''
    for _ in range(6):
        n, r = divmod(n, base)
        s = UNIQUE_CODE_ALPHABET[r] + s
    return s


taken = set(UniqueLink.objects.values_list('code', flat=True))
offset = (len(UNIQUE_CODE_ALPHABET) - 1) * len(UNIQUE_CODE_ALPHABET) ** 5  # 'Z.....' oralig'i
codes, n = [], 0
while len(codes) < N_USERS * PER_USER:
    c = code_for(offset + n)
    n += 1
    if c not in taken:
        codes.append(c)

# 3. Linklar va postlar (user yoshi bo'yicha)
bucket_of_user = []
for share, lo, hi in AGE_BUCKETS:
    bucket_of_user += [(lo, hi)] * int(round(share * N_USERS))
bucket_of_user = (bucket_of_user + [AGE_BUCKETS[-1][1:]] * N_USERS)[:N_USERS]

links = [UniqueLink(user=u, code=codes[k * PER_USER + j], status='posted')
         for k, u in enumerate(users) for j in range(PER_USER)]
UniqueLink.objects.bulk_create(links, batch_size=5000)
print(f"Linklar: {len(links)} ({time.time() - t0:.0f} s)")

posts = []
for idx, link in enumerate(links):
    k = idx // PER_USER
    lo, hi = bucket_of_user[k]
    age = lo + (hi - lo) * ((k * 7919) % 1000) / 1000
    posts.append(Post(link=link, ig_media_id=f'bench_media_{k}_{idx % PER_USER}', status='published',
                      posted_at=now - age, views=50 + (idx % 300), next_check_at=now))
Post.objects.bulk_create(posts, batch_size=5000)
print(f"Postlar: {len(posts)} ({time.time() - t0:.0f} s)")

# 4. Mock /me/media ro'yxati (Redis)
r = get_redis_client()
pipe = r.pipeline()
for k in range(N_USERS):
    pipe.set(f"dry_run:sim:token_media:dry_run_tok_bench_{k}",
             json.dumps([f'bench_media_{k}_{j}' for j in range(PER_USER)]))
pipe.execute()

with connection.cursor() as cur:
    cur.execute("ANALYZE tracker_post; ANALYZE tracker_uniquelink; ANALYZE tracker_instagramuser;")

dist = {f"{lo.days}-{hi.days} kun": int(round(s * 100)) for s, lo, hi in AGE_BUCKETS}
print(f"OK: {len(users)} user x {PER_USER} = {len(posts)} post, yosh taqsimoti (%): {dist}, {time.time() - t0:.0f} s")
