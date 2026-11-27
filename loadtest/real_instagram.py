"""
HAQIQIY Instagram bilan bitta sinov (asosiy sayt, real rejim). ./loadtest.sh real <ig_id> <video.mp4>
Bu skript asosiy sayt konteynerida ishlaydi va tester akkauntga HAQIQIY ochiq Reels joylaydi.

Bosqichlar:
  1. Akkaunt: token ishlaydimi, turi Business/Creator mi (Instagram API).
  2. Video: faylni yuklaydi, davomiylik (3-90 s) va 9:16 tekshiruvi / konvertatsiya.
  3. Joylash: Instagram'ga Reels, permalink.
  4. Views: har REAL_POLL_SECONDS (60) da statistika, REAL_VIEWS_MINUTES (20) gacha views > 0 bo'lishini kutadi.
  5. O'chirish: siz postni Instagram ilovasida o'chirasiz; tizim har REAL_DELETE_POLL (30) soniyada
     tekshiradi va ketma-ket DELETE_CONFIRM_ATTEMPTS (3) marta topilmasa 'deleted' qiladi
     (REAL_DELETE_MINUTES (15) gacha kutadi).

Muhit: REAL_IG_ID, REAL_VIDEO (/app ichidagi yo'l), REAL_CONFIRM=yes.
"""
import os
import time
from pathlib import Path

from django.conf import settings
from django.core.files import File

from tracker.models import InstagramUser, Post, UniqueLink, Video
from tracker.services import check_instagram_account_type, publish_reels_for_link, update_post_metrics
from tracker.video_utils import get_video_info, process_video_file

if settings.INSTAGRAM_DRY_RUN or os.getenv('REAL_CONFIRM') != 'yes':
    raise SystemExit("XATO: faqat real rejimda va REAL_CONFIRM=yes bilan ishlaydi.")

ig = InstagramUser.objects.get(id=int(os.environ['REAL_IG_ID']))
src = Path(os.environ['REAL_VIDEO'])
POLL = int(os.getenv('REAL_POLL_SECONDS', '60'))
VIEWS_MIN = int(os.getenv('REAL_VIEWS_MINUTES', '20'))
DEL_POLL = int(os.getenv('REAL_DELETE_POLL', '30'))
DEL_MIN = int(os.getenv('REAL_DELETE_MINUTES', '15'))
t_start = time.time()


def say(step: str, msg: str):
    print(f"[{time.time() - t_start:7.1f}s] {step}: {msg}", flush=True)


# 1. Akkaunt
assert ig.status == 'connected' and ig.access_token, f"akkaunt ulanmagan: {ig.status}"
acc_type = check_instagram_account_type(ig.access_token, ig.ig_user_id, account_id=ig.id)
say("1. Akkaunt", f"{ig.name} (#{ig.id}), turi {acc_type}")
assert acc_type != 'PERSONAL', "Personal akkauntga Reels joylab bo'lmaydi"

# 2. Video
info = get_video_info(str(src))
say("2. Video", f"{src.name}: {info.get('width')}x{info.get('height')}, {info.get('duration', 0):.1f} s, {src.stat().st_size // 1024} KB")
with open(src, 'rb') as f:
    video = Video.objects.create(title=f"Real sinov {time.strftime('%Y-%m-%d %H:%M')}", owner=ig, is_default=False,
                                 is_active=True, status='processing', file=File(f, name=src.name))
ok, err = process_video_file(video)
video.status, video.processing_error = ('ready', None) if ok else ('failed', err)
video.save(update_fields=['status', 'processing_error'])
assert ok, f"video yaroqsiz: {err}"
say("2. Video", f"tayyor (#{video.id})")

# 3. Joylash
link = UniqueLink.objects.create(user=ig, video=video)
t0 = time.time()
post = publish_reels_for_link(link.id, caption=f"InstaChecker sinov #{link.code}", wait_for_ready=True)
say("3. Joylash", f"✅ {time.time() - t0:.0f} s da chiqdi: {post.permalink} (media {post.ig_media_id}, post #{post.id})")

# 4. Views
deadline = time.time() + VIEWS_MIN * 60
while True:
    post = update_post_metrics(Post.objects.get(id=post.id))
    say("4. Statistika", f"views={post.views} likes={post.likes} comments={post.comments_count} holat={post.status}")
    if post.views > 0:
        say("4. Statistika", "✅ views kelyapti")
        break
    if time.time() > deadline:
        say("4. Statistika", f"❌ {VIEWS_MIN} daqiqada views 0 (Instagram insights kechikishi yoki ruxsat yo'q)")
        break
    time.sleep(POLL)

# 5. O'chirish
print("\n" + "=" * 70)
print(f">>> Endi postni Instagram ilovasida O'CHIRING: {post.permalink}")
print(f">>> Tizim har {DEL_POLL} s tekshiradi, {DEL_MIN} daqiqagacha kutadi.")
print("=" * 70 + "\n", flush=True)
deadline = time.time() + DEL_MIN * 60
attempts = int(getattr(settings, 'DELETE_CONFIRM_ATTEMPTS', 3))
while time.time() < deadline:
    post = update_post_metrics(Post.objects.get(id=post.id))
    say("5. O'chirish", f"holat={post.status}, topilmadi {post.missing_checks}/{attempts}")
    if post.status == 'deleted':
        say("5. O'chirish", f"✅ tizim sezdi: {post.deleted_detected_at:%H:%M:%S} UTC")
        break
    time.sleep(DEL_POLL)
else:
    say("5. O'chirish", f"❌ {DEL_MIN} daqiqada 'deleted' bo'lmadi (post o'chirilmaganmi?)")
print(f"\nJami: {(time.time() - t_start) / 60:.1f} daqiqa. Post #{post.id}, video #{video.id}")
