import logging
import os
from collections import defaultdict
from datetime import timedelta

import requests
from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from . import ai, instagram, media
from .models import AiConfig, InstagramAccount, Post, PostStat, Prize, Topic, Video
from .services import award_prizes, next_check_time

logger = logging.getLogger(__name__)

MAX_ENQUEUE = 5000
CONTAINER_WAIT = 20


def _set(obj, **fields):
    for k, v in fields.items():
        setattr(obj, k, v)
    obj.save(update_fields=list(fields))


def _token_broken(account):
    _set(account, status='needs_reauth')
    logger.warning('token yaroqsiz: %s', account)


# ---------- Video ----------

@shared_task(bind=True, acks_late=True, max_retries=3)
def prepare_video(self, video_id: int):

    video = Video.objects.filter(pk=video_id).first()
    if not video:
        return
    try:
        info = media.prepare(video.file.path)
    except media.VideoError as exc:
        _set(video, status='failed', error=str(exc))
        Post.objects.filter(video=video, status='preparing').update(status='failed', last_error=str(exc))
        return
    _set(video, status='ready', error='', duration=info['duration'])
    if video.owner_id is None:
        # yangi umumiy video tayyor — eskisi o'rnini egallaydi (eski postlar saqlanib qoladi)
        Video.objects.filter(owner=None, is_active=True).exclude(pk=video.pk).update(is_active=False)

    for pk in Post.objects.filter(video=video, status='preparing').values_list('pk', flat=True):
        Post.objects.filter(pk=pk).update(status='pending')
        publish_post.delay(pk)

    # ovoz matni (AI tekshiruvi uchun) — joylashni kutdirmaydi
    try:
        # _set(video, transcript=ai.transcribe(video.file.path))  # eski
        _set(video, transcript=ai.transcribe(video.file.path), transcribed_at=timezone.now())
    except ai.AiError as exc:
        logger.warning('video %s transkripsiya: %s', video_id, exc)


# ---------- Instagramga joylash ----------

@shared_task(bind=True, acks_late=True, max_retries=90)
def publish_post(self, post_id: int):

    post = Post.objects.select_related('video', 'user__instagram').filter(pk=post_id).first()
    if not post or post.status not in ('pending', 'processing'):
        return
    account = getattr(post.user, 'instagram', None)
    if not account or account.status != 'connected':
        _set(post, last_error='instagram akkaunt ulanmagan yoki qayta ulash kerak')
        return

    try:
        # 1-bosqich: konteyner
        if not post.container_id:
            if instagram.publishing_quota_left(account.ig_user_id, account.access_token) <= 0:
                _set(post, last_error='24 soatlik post limiti tugagan, 1 soatdan keyin qayta urinadi')
                raise self.retry(countdown=3600)
            with transaction.atomic():
                post = Post.objects.select_for_update().get(pk=post_id)
                if post.container_id or post.status != 'pending':
                    return  # boshqa worker allaqachon boshlagan
                video_url = settings.PUBLIC_BASE_URL + post.video.file.url
                container_id = instagram.create_container(account.ig_user_id, account.access_token, video_url, post.caption)
                _set(post, container_id=container_id, status='processing', last_error='')
            raise self.retry(countdown=15)

        # 2-bosqich: Instagram videoni qayta ishlayaptimi
        code, status_text = instagram.container_status(post.container_id, account.access_token)
        if code == 'IN_PROGRESS':
            if self.request.retries >= self.max_retries:
                # retry_stuck_posts keyinroq yana tekshiradi
                _set(post, last_error='Instagram videoni juda uzoq qayta ishlamoqda')
                return
            raise self.retry(countdown=CONTAINER_WAIT)
        if code in ('ERROR', 'EXPIRED'):
            _set(post, status='failed', last_error=f'Instagram videoni qabul qilmadi: {code} {status_text}'[:500])
            return

        # 3-bosqich: publish
        with transaction.atomic():
            post = Post.objects.select_for_update().get(pk=post_id)
            if post.ig_media_id or post.status != 'processing':
                return
            media_id = instagram.publish_container(account.ig_user_id, account.access_token, post.container_id)
            info = instagram.get_media(media_id, account.access_token, 'permalink,timestamp')
            now = timezone.now()
            # next_check_at=now + timedelta(hours=1) — qat'iy; sinovda statistika 5 daqiqalik testga sig'masdi
            _set(post, ig_media_id=media_id, permalink=info.get('permalink') or '', status='published',
                 published_at=now, next_check_at=now + timedelta(seconds=settings.FIRST_CHECK_SECONDS),
                 last_error='')
    except instagram.InstagramError as exc:
        if exc.kind == 'token':
            _token_broken(account)
            _set(post, last_error=str(exc)[:500])
            return
        if self.request.retries < self.max_retries and exc.kind in ('rate', 'other'):
            countdown = min(60 * 2 ** self.request.retries, 3600) if exc.kind == 'rate' else 30
            _set(post, last_error=str(exc)[:500])
            raise self.retry(countdown=countdown)
        _set(post, status='failed', last_error=str(exc)[:500])
        return

    logger.info('joylandi: post=%s media=%s', post.pk, post.ig_media_id)
    queue_analysis(post.pk)


@shared_task
def retry_stuck_posts():
    # 30 daqiqadan ko'p pending/processing da qolgan postlarni qayta tekshirish
    cutoff = timezone.now() - timedelta(minutes=30)
    ids = list(Post.objects.filter(status__in=('pending', 'processing'), updated_at__lt=cutoff)
               .values_list('id', flat=True)[:1000])
    for pk in ids:
        Post.objects.filter(pk=pk).update(updated_at=timezone.now())
        publish_post.delay(pk)
    stuck_videos = set(Post.objects.filter(status='preparing', updated_at__lt=cutoff).values_list('video_id', flat=True)[:200])
    for video_id in stuck_videos:
        Post.objects.filter(video_id=video_id, status='preparing').update(updated_at=timezone.now())
        prepare_video.delay(video_id)
    # AI tekshiruvi navbatda qolib ketgan bo'lsa
    stuck_ai = list(Post.objects.filter(ai_status__in=('pending', 'running'), updated_at__lt=cutoff)
                    .values_list('id', flat=True)[:500])
    for pk in stuck_ai:
        queue_analysis(pk)
    return len(ids) + len(stuck_videos) + len(stuck_ai)


# ai tekshiruvi

def queue_analysis(post_id: int):
    Post.objects.filter(pk=post_id).update(ai_status='pending', ai_error='')
    analyze_post.delay(post_id)


def _post_transcript(post):
    # if post.video_id:
    if post.video_id and (post.video.transcribed_at is not None or post.video.file):
        # if not post.video.transcript:
        if post.video.transcribed_at is None:
            _set(post.video, transcript=ai.transcribe(post.video.file.path), transcribed_at=timezone.now())
        return post.video.transcript
    account = post.user.instagram
    if instagram.is_fake():
        return ''
    try:
        url = instagram.get_media(post.ig_media_id, account.access_token, 'media_url').get('media_url')
        path = media.download(url)
    except (instagram.InstagramError, requests.RequestException) as exc:
        raise ai.AiError(f"Videoni Instagram'dan olib bo'lmadi: {exc}", retry=True) from exc
    try:
        return ai.transcribe(path)
    finally:
        os.remove(path)


@shared_task(bind=True, acks_late=True, max_retries=5)
def analyze_post(self, post_id: int):
    post = Post.objects.select_related('video', 'user__instagram').filter(pk=post_id).first()
    if not post or post.status not in ('published', 'deleted'):
        return
    config = AiConfig.get()
    topics = list(Topic.objects.filter(is_active=True))
    if not config.enabled:
        _set(post, ai_status='off')
        delete_video_file(post)
        return
    _set(post, ai_status='running', ai_error='')
    try:
        transcript = _post_transcript(post)
        _set(post, transcript=transcript)
        # mavzu yo'q bo'lsa faqat caption'dagi majburiy so'zlar tekshiriladi (Claude chaqirilmaydi)
        result = ai.analyze(transcript, post.caption, topics, config.instructions) if topics else {'topics': []}
    except ai.AiError as exc:
        if exc.retry and self.request.retries < self.max_retries:
            _set(post, ai_status='pending', ai_error=str(exc)[:500])
            raise self.retry(countdown=120 * 2 ** self.request.retries)
        _set(post, ai_status='failed', ai_error=str(exc)[:500])
        delete_video_file(post)
        return

    score, passed = ai.decide(result, post.caption, config.words())
    _set(post, ai_result=result, ai_score=score, ai_passed=passed, ai_status='done',
         ai_checked_at=timezone.now(), ai_error='')
    logger.info('AI: post=%s score=%s passed=%s', post.pk, score, passed)
    if post.passed:
        award_prizes(post)
    delete_video_file(post)


def delete_video_file(post):

    video = post.video
    if not video or video.owner_id is None or not video.file:
        return
    others = Post.objects.filter(video=video).exclude(pk=post.pk)
    if (others.exclude(status__in=('published', 'deleted', 'failed')).exists()
            or others.filter(ai_status__in=('pending', 'running')).exists()):
        return
    video.file.delete(save=False)
    _set(video, file='')
    logger.info('video %s fayli o\'chirildi (post=%s joylangan)', video.pk, post.pk)


# ---------- Kuzatuv ----------

@shared_task
def schedule_due_checks():
    now = timezone.now()
    cache.set('last_schedule_due_checks', now, 24 * 3600)
    rows = list(
        Post.objects.filter(status='published', next_check_at__lte=now, user__instagram__status='connected')
        .order_by('next_check_at').values_list('id', 'user_id')[:MAX_ENQUEUE]
    )
    if not rows:
        return 0
    Post.objects.filter(id__in=[r[0] for r in rows]).update(next_check_at=now + timedelta(minutes=15))

    by_user = defaultdict(list)
    for post_id, user_id in rows:
        by_user[user_id].append(post_id)
    for user_id, post_ids in by_user.items():
        check_user_posts.delay(user_id, post_ids)
    return len(rows)


@shared_task(acks_late=True)
def check_user_posts(user_id: int, post_ids: list[int]):
    account = InstagramAccount.objects.filter(user_id=user_id).first()
    posts = list(Post.objects.filter(id__in=post_ids, status='published'))
    if not account or account.status != 'connected' or not posts:
        return
    now = timezone.now()
    token = account.access_token

    try:
        found = instagram.list_media(token, {p.ig_media_id: p.views for p in posts})
    except instagram.InstagramError as exc:
        if exc.kind == 'token':
            _token_broken(account)
            return
        delay = timedelta(minutes=30 if exc.kind == 'rate' else 15)
        Post.objects.filter(id__in=post_ids).update(next_check_at=now + delay, last_error=str(exc)[:500])
        logger.warning('tekshiruv xatosi user=%s: %s', user_id, exc)
        return

    stats, changed_posts, grown = [], [], []
    for post in posts:
        m = found.get(post.ig_media_id)
        try:
            if m is None:
                m = instagram.get_media_stats(post.ig_media_id, token)
            if m['views'] is None:
                # m['views'] = instagram.get_views(post.ig_media_id, token)
                m.update(instagram.get_insights(post.ig_media_id, token))
                m.setdefault('views', 0)
        except instagram.InstagramError as exc:
            if exc.kind == 'gone':
                _set(post, status='deleted', deleted_at=now, next_check_at=None, last_error="post o'chirilgan")
                continue
            if exc.kind == 'token':
                _token_broken(account)
                return
            post.last_error = str(exc)[:500]
            post.next_check_at = now + timedelta(minutes=30 if exc.kind == 'rate' else 15)
            changed_posts.append(post)
            continue

        views = max(post.views, m['views'])
        reach = max(post.reach, m.get('reach') or 0)
        shares = m.get('shares', post.shares)
        saved = m.get('saved', post.saved)
        if views > post.views:
            grown.append(post)
        ozgardi = (views != post.views or m['likes'] != post.likes or m['comments'] != post.comments
                   or reach != post.reach or shares != post.shares or saved != post.saved)
        if ozgardi:
            stats.append(PostStat(post=post, views=views, likes=m['likes'], comments=m['comments'],
                                  reach=reach, shares=shares, saved=saved))
        post.views = views
        post.likes = m['likes']
        post.comments = m['comments']
        post.reach = reach
        post.shares = shares
        post.saved = saved
        post.last_checked_at = now
        post.last_error = ''
        post.next_check_at = next_check_time(post, now)
        if instagram.last_usage > 80:
            # limitga yaqin — sekinlashamiz
            post.next_check_at += timedelta(hours=1)
        changed_posts.append(post)

    with transaction.atomic():
        PostStat.objects.bulk_create(stats)
        Post.objects.bulk_update(changed_posts, ['views', 'likes', 'comments', 'reach', 'shares', 'saved',
                                                 'last_checked_at', 'next_check_at', 'last_error'])
    for post in grown:
        award_prizes(post)


# ---------- Sovg'a xabari ----------

@shared_task(bind=True, max_retries=5)
def send_prize_notification(self, prize_id: int):
    prize = Prize.objects.select_related('user__profile', 'post').filter(pk=prize_id, notified_at__isnull=True).first()
    if not prize:
        return
    profile = getattr(prize.user, 'profile', None)
    chat_id = profile.telegram_chat_id if profile else None
    if not settings.TELEGRAM_BOT_TOKEN or not chat_id:
        return

    text = (f"Tabriklaymiz! Postingiz {prize.threshold} ko'rishga yetdi va sizga sovg'a berildi.\n"
            f"{prize.post.permalink}")
    try:
        r = requests.post(f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage',
                          data={'chat_id': chat_id, 'text': text}, timeout=15)
        r.raise_for_status()
    except requests.RequestException as exc:
        raise self.retry(exc=exc, countdown=60 * 2 ** self.request.retries)
    _set(prize, notified_at=timezone.now())


# ---------- Token va obunachilar ----------

@shared_task
def refresh_tokens():
    # har kuni: muddati 10 kundan kam qolgan tokenlarni yangilash
    soon = timezone.now() + timedelta(days=10)
    for acc in InstagramAccount.objects.filter(status='connected', token_expires_at__lt=soon).iterator():
        try:
            data = instagram.refresh_token(acc.access_token)
            _set(acc, access_token=data['access_token'],
                 token_expires_at=timezone.now() + timedelta(seconds=int(data.get('expires_in', 5184000))))
        except instagram.InstagramError as exc:
            logger.warning('token yangilanmadi (%s): %s', acc, exc)
            if exc.kind == 'token':
                _token_broken(acc)


@shared_task
def refresh_followers():
    ids = list(InstagramAccount.objects.filter(status='connected').values_list('id', flat=True))
    for pk in ids:
        refresh_account_followers.delay(pk)
    return len(ids)


@shared_task
def refresh_account_followers(account_id: int):
    acc = InstagramAccount.objects.filter(pk=account_id, status='connected').first()
    if not acc:
        return
    try:
        profile = instagram.get_profile(acc.access_token)
    except instagram.InstagramError as exc:
        if exc.kind == 'token':
            _token_broken(acc)
        else:
            logger.warning('obunachilar yangilanmadi (%s): %s', acc, exc)
        return
    _set(acc, followers_count=profile['followers_count'],
         profile_picture_url=profile.get('profile_picture_url') or acc.profile_picture_url)
