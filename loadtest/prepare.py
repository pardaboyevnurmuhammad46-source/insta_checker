"""
Yuk testi stack'ining bazasini tayyorlaydi. Faqat docker-compose.loadtest.yml ichida ishlaydi:
    docker compose -f docker-compose.loadtest.yml exec -T web python manage.py shell < loadtest/prepare.py

1. Statistika benchmark'idan qolgan 'bench*' akkauntlarni o'chiradi (100k post yuk testini buzmasin).
2. lt1..ltN (LT_ACCOUNTS, standart 1000) test akkauntlarini yaratadi: parol LT_PASSWORD,
   Instagram "ulangan" (soxta dry_run_tok_ token, mock client).
3. Oldingi testlardan qolgan postlar, linklar va shaxsiy videolarni tozalaydi: har test toza boshlanadi.
4. admin (LT_ADMIN_PASSWORD) va haqiqiy videolarni yaratadi (ffmpeg):
   - default 9:16 video (joylash uchun),
   - loadtest/.cache/video_16x9.mp4 (video quvurida 9:16 konvertatsiyasini sinash uchun).
"""
import os
import subprocess
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from tracker.models import InstagramUser, Notification, UniqueLink, Video

if not settings.INSTAGRAM_DRY_RUN or not settings.LOADTEST_ALLOW_MOCK:
    raise SystemExit("XATO: bu yuk testi stack'i emas (mock + LOADTEST_ALLOW_MOCK kerak). Asosiy bazaga tegilmaydi.")

N = int(os.getenv('LT_ACCOUNTS', '1000'))
PASSWORD = os.getenv('LT_PASSWORD', 'loadtest123')
U = get_user_model()
now = timezone.now()


def make_video(path: Path, size: str, seconds: int) -> None:
    if path.exists() and path.stat().st_size > 1024:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        'ffmpeg', '-y', '-loglevel', 'error',
        '-f', 'lavfi', '-i', f'testsrc=size={size}:rate=30:duration={seconds}',
        '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(path),
    ], check=True)


# 1. Benchmark ma'lumoti
bench = InstagramUser.objects.filter(name__startswith='bench')
bench_count = bench.count()
bench.delete()

# 2. Akkauntlar
pw_hash = make_password(PASSWORD)  # bir marta: 1000 x ~0,3 s bo'lmasligi uchun
names = [f'lt{i}' for i in range(1, N + 1)]
existing = set(U.objects.filter(username__in=names).values_list('username', flat=True))
U.objects.bulk_create([U(username=n, password=pw_hash) for n in names if n not in existing], batch_size=1000)
U.objects.filter(username__in=names).update(password=pw_hash, is_staff=False, is_superuser=False, is_active=True)
users = {u.username: u for u in U.objects.filter(username__in=names)}
ig_by_user = {ig.user_id: ig for ig in InstagramUser.objects.filter(user__in=users.values())}
for name, u in users.items():
    i = int(name[2:])
    ig = ig_by_user.get(u.id) or InstagramUser(user=u, name=name)
    ig.name = name
    ig.ig_user_id = f'1784{i:010d}'
    ig.access_token = f'dry_run_tok_{i}'
    ig.status = 'connected'
    ig.token_expires_at = now + timedelta(days=60)
    ig.save()
lt_ig = InstagramUser.objects.filter(user__username__in=names)

# 3. Oldingi test qoldiqlari (postlar linklar bilan CASCADE o'chadi)
old_links = UniqueLink.objects.filter(user__in=lt_ig).delete()[1].get('tracker.UniqueLink', 0)
Notification.objects.filter(user__in=lt_ig).delete()
Video.objects.filter(owner__in=lt_ig).delete()
# Ro'yxatdan o'tish testi (bitta) yaratgan akkauntlar
U.objects.filter(username__startswith='bitta_').delete()
InstagramUser.objects.filter(user__isnull=True, name__startswith='Bitta').delete()

# 4. Admin va videolar
admin, _ = U.objects.get_or_create(username=os.getenv('LT_ADMIN', 'admin'))
admin.set_password(os.getenv('LT_ADMIN_PASSWORD', 'admin123'))
admin.is_staff = admin.is_superuser = True
admin.save()

rel = 'videos/loadtest_default_9x16.mp4'
make_video(Path(settings.MEDIA_ROOT) / rel, '1080x1920', 5)
video = Video.objects.filter(file=rel).first()
if not video:
    video = Video.objects.create(title='Yuk testi default video (9:16)', file=rel, status='ready')
Video.objects.exclude(id=video.id).filter(is_default=True).update(is_default=False)
Video.objects.filter(id=video.id).update(is_default=True, is_active=True, status='ready')
make_video(Path(settings.BASE_DIR) / 'loadtest' / '.cache' / 'video_16x9.mp4', '1280x720', 8)

print(f"OK: {len(users)} akkaunt (lt1..lt{N}, parol {PASSWORD}), "
      f"o'chirildi: {bench_count} benchmark akkaunt, {old_links} eski link; default video #{video.id}")
