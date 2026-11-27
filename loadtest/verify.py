"""
Locust ko'rgan raqamlarni yuk testi stack'i bazasi bilan solishtiradi. ./loadtest.sh verify chaqiradi:
    docker compose -f docker-compose.loadtest.yml exec -T -e LT_COUNTS=/app/... web python manage.py shell < loadtest/verify.py

LT_COUNTS: oxirgi test papkasidagi locust_counts.json (locustfile.py test oxirida yozadi).
"""
import json
import os
from datetime import datetime

from django.conf import settings
from django.db.models import Sum

from tracker.models import Post, UniqueLink, Video

if not settings.INSTAGRAM_DRY_RUN or not settings.LOADTEST_ALLOW_MOCK:
    raise SystemExit("XATO: bu yuk testi stack'i emas.")

data = json.load(open(os.environ['LT_COUNTS']))
start = datetime.fromisoformat(data['started_at'])
counts = data['counts']
lt = {'user__user__username__startswith': 'lt'}
rows = []


def row(name: str, locust, db, ok: bool, note: str = ''):
    rows.append((name, locust, db, ok, note))


# 1. Qabul qilingan joylash (202) = test davomida yaratilgan post
links = UniqueLink.objects.filter(created_at__gte=start, post__isnull=False, **lt)
row("Joylash qabul qilindi (202) = yangi post", counts['publish_202'], links.count(),
    counts['publish_202'] == links.count())

# 2. Yuklangan video (201) = bazadagi yangi video
videos = Video.objects.filter(created_at__gte=start, owner__user__username__startswith='lt')
row("Video yuklandi (201) = bazadagi video", counts['upload_201'], videos.count(), counts['upload_201'] == videos.count())

# 3. Locust kimning postini ko'rgan bo'lsa, bazada ham o'sha userniki
seen = {(u, pid) for u, ids in data['posts_seen'].items() for pid in ids}
owner_of = dict(Post.objects.filter(id__in={p for _, p in seen}).values_list('id', 'link__user__user__username'))
wrong_owner = [(u, p, owner_of.get(p)) for u, p in seen if owner_of.get(p) != u]
row("Ko'rilgan postlar egasi bazada ham o'sha user", len(seen), len(seen) - len(wrong_owner), not wrong_owner,
    f"mos kelmadi: {wrong_owner[:3]}" if wrong_owner else '')

# 4. Locust 'published' deb ko'rgan postlar bazada haqiqatan nashr qilingan
pub = {pid for ids in data['published_seen'].values() for pid in ids}
db_pub = Post.objects.filter(id__in=pub, status__in=['published', 'verified', 'deleted'], ig_media_id__isnull=False)
row("'published' ko'rilgan = bazada nashr qilingan", len(pub), db_pub.count(), len(pub) == db_pub.count())

# 5. Oxirgi ko'rilgan summary bazadagidan oshmasligi kerak (views faqat o'sadi, postlar o'chirilmaydi)
bad = []
for u, s in data['last_summary'].items():
    qs = Post.objects.filter(link__user__user__username=u)
    n, v = qs.count(), qs.aggregate(v=Sum('views'))['v'] or 0
    if s['posts_count'] > n or s['total_views'] > v:
        bad.append((u, s, {'posts_count': n, 'total_views': v}))
row("Summary (postlar, views) <= bazadagi", len(data['last_summary']), len(data['last_summary']) - len(bad), not bad,
    f"{bad[:2]}" if bad else '')

print(f"Test oynasi: {data['started_at'][:19]} .. {data['finished_at'][:19]} UTC, {len(data['accounts'])} akkaunt")
print(f"Locust qo'shimcha: 409 (jarayonda) {counts.get('publish_409', 0)}, 429 (limit) {counts.get('publish_429', 0)}, "
      f"400 (video tayyorlanmoqda) {counts.get('publish_400_video_processing', 0)}, login {counts['logins']}\n")
print(f"{'tekshiruv':<46}{'Locust':>9}{'Baza':>9}  natija")
for name, a, b, ok, note in rows:
    print(f"{name:<46}{a:>9}{b:>9}  {'✅' if ok else '❌'} {note}")
failed = sum(1 for r in rows if not r[3])
print(f"\nVERIFY: {len(rows) - failed}/{len(rows)} ✅" + ('' if not failed else f"  ({failed} ta mos kelmadi)"))
