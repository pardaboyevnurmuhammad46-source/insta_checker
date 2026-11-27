"""
Yuk testi uchun 1000 ta test akkauntni tayyorlaydi (faqat INSTAGRAM_MODE=mock da!).

Faqat ALOHIDA yuk testi stack'ida ishlaydi (docker-compose.loadtest.yml), asosiy bazaga tegmaydi.
run_stages.sh o'zi chaqiradi:
    docker compose -f docker-compose.loadtest.yml exec -T web python manage.py shell < loadtest/prepare_users.py

Nima qiladi:
1. loadtest1..loadtest1000 userlarni yaratadi/parolini yangilaydi (oddiy user, admin emas).
2. Har biriga "ulangan" InstagramUser beradi: soxta dry_run_tok_ token, mock client bilan ishlaydi.
   Bu shart: ulanmagan user publish qilsa 400 oladi (oldingi testdagi 612 ta xato sababi).
3. Avvalgi testlardan qotib qolgan queued/publishing postlarni failed qiladi, aks holda
   o'sha userlar butun test davomida 409 ("jarayonda post bor") oladi.
4. Admin (LOADTEST_ADMIN_USERNAME / _PASSWORD) va haqiqiy 9:16 default videoni (ffmpeg) yaratadi.
"""
import os
import subprocess
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from tracker.models import InstagramUser, Post, Video

if not settings.INSTAGRAM_DRY_RUN or not settings.LOADTEST_ALLOW_MOCK:
    raise SystemExit("XATO: bu yuk testi stack'i emas (INSTAGRAM_MODE=mock va LOADTEST_ALLOW_MOCK=1 kerak). "
                     "Asosiy bazaga test akkauntlar yozilmaydi. To'xtatildi.")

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

admin_name = os.getenv('LOADTEST_ADMIN_USERNAME', 'admin')
admin, _ = U.objects.get_or_create(username=admin_name)
admin.set_password(os.getenv('LOADTEST_ADMIN_PASSWORD', 'admin123'))
admin.is_staff = admin.is_superuser = True
admin.save()

video = Video.objects.filter(is_default=True, is_active=True, status='ready').first()
if not video or not video.file or video.file.size < 1024:
    # Haqiqiy, Reels talablariga mos video: 1080x1920 (9:16), 5 soniya, ovozli
    rel = 'videos/loadtest_default.mp4'
    path = Path(settings.MEDIA_ROOT) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        'ffmpeg', '-y', '-loglevel', 'error',
        '-f', 'lavfi', '-i', 'testsrc=size=1080x1920:rate=30:duration=5',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=5',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(path),
    ], check=True)
    Video.objects.filter(is_default=True).update(is_default=False)
    video = Video.objects.create(title='Yuk testi default video', file=rel, is_default=True, is_active=True, status='ready')

print(f"OK: {len(users)} ta user ulangan, {stale} ta qotgan post tozalandi, default video: #{video.id} ({video.title})")
