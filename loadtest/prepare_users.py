"""
Yuk testi uchun 1000 ta test akkauntni tayyorlaydi (faqat INSTAGRAM_MODE=mock da!).

Ishga tushirish (run_stages.sh o'zi chaqiradi):
    docker compose exec -T web python manage.py shell < loadtest/prepare_users.py

Nima qiladi:
1. loadtest1..loadtest1000 userlarni yaratadi/parolini yangilaydi (oddiy user, admin emas).
2. Har biriga "ulangan" InstagramUser beradi: soxta dry_run_tok_ token, mock client bilan ishlaydi.
   Bu shart: ulanmagan user publish qilsa 400 oladi (oldingi testdagi 612 ta xato sababi).
3. Avvalgi testlardan qotib qolgan queued/publishing postlarni failed qiladi, aks holda
   o'sha userlar butun test davomida 409 ("jarayonda post bor") oladi.
4. Default video tayyor (ready) ekanini tekshiradi.
"""
import os
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from tracker.models import InstagramUser, Post, Video

if not settings.INSTAGRAM_DRY_RUN:
    raise SystemExit("XATO: INSTAGRAM_MODE=mock emas. Soxta tokenlar haqiqiy Instagram'ga ketadi. To'xtatildi.")

N = int(os.getenv('LOADTEST_USERS', '1000'))
PASSWORD = os.getenv('LOADTEST_PASSWORD', 'loadtest123')

U = get_user_model()
pw_hash = make_password(PASSWORD)  # bir marta hash: 1000 x ~0.3s bo'lmasligi uchun
now = timezone.now()

existing = {u.username: u for u in U.objects.filter(username__startswith='loadtest')}
to_create = [U(username=f'loadtest{i}', password=pw_hash) for i in range(1, N + 1) if f'loadtest{i}' not in existing]
U.objects.bulk_create(to_create, batch_size=500)
U.objects.filter(username__in=[f'loadtest{i}' for i in range(1, N + 1)]).update(
    password=pw_hash, is_staff=False, is_superuser=False, is_active=True,
)

users = list(U.objects.filter(username__in=[f'loadtest{i}' for i in range(1, N + 1)]))
ig_by_user = {ig.user_id: ig for ig in InstagramUser.objects.filter(user__in=users)}
for u in users:
    i = int(u.username.removeprefix('loadtest'))
    ig = ig_by_user.get(u.id) or InstagramUser(user=u, name=f'lt{i}')
    ig.ig_user_id = f'1784{i:010d}'
    ig.access_token = f'dry_run_tok_{i}'  # EncryptedTextField: save() da shifrlanadi
    ig.status = 'connected'
    ig.token_expires_at = now + timedelta(days=60)
    ig.save()

stale = Post.objects.filter(
    link__user__user__username__startswith='loadtest',
    status__in=['queued', 'publishing'],
).update(status='failed', error='Oldingi yuk testidan qolgan (prepare_users tozaladi)')

video = Video.objects.filter(is_default=True, is_active=True).first()
if not video or video.status != 'ready':
    raise SystemExit("XATO: faol default video yo'q yoki tayyor emas. Admin paneldan default video yuklang.")

print(f"OK: {len(users)} ta user ulangan, {stale} ta qotgan post tozalandi, default video: #{video.id} ({video.title})")
