import logging
import math
from datetime import timedelta
from celery import shared_task, group
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from .models import Post, InstagramUser, UniqueLink, Notification
from .rate_limiter import rate_limiter
from .instagram_errors import mask_sensitive_data, get_redis_client, InstagramErrorType
from .instagram_client import get_instagram_client
from .services import (
    publish_reels_for_link,
    finalize_reels_publish,
    check_content_publishing_limit,
    update_post_metrics,
    refresh_user_token,
    sync_user_media,
    bulk_save_posts_metrics,
    register_media_missing,
    fetch_post_metrics_from_instagram,
    calculate_next_check,
    check_and_award_prizes,
    is_simulated_mode,
    InstagramPublishError,
    InstagramMetricsError,
    InstagramRateLimitError,
    InstagramNetworkError,
    TokenInvalid,
)
from .video_utils import process_video_file

from celery.exceptions import Retry

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def publish_reels_task(self, link_id: int, caption: str = ''):
    logger.info("Reels yuklash vazifasi boshlandi: link_id=%s", link_id)
    try:
        # Container yaratiladi va video yuklanadi, Meta qayta ishlashini KUTMAYMIZ:
        # holatni finalize_reels_publish_task retry(countdown) bilan tekshiradi, worker slot bo'shaydi.
        post = publish_reels_for_link(link_id=link_id, caption=caption, wait_for_ready=False)
        if post.status == 'published':
            return {"post_id": post.id, "ig_media_id": post.ig_media_id, "status": post.status}
        finalize_reels_publish_task.apply_async(args=[post.id], countdown=FINALIZE_DELAYS[0])
        logger.info("Container yaratildi, holat tekshiruvi rejalashtirildi: post_id=%s", post.id)
        return {"post_id": post.id, "container_id": post.ig_container_id, "status": post.status}
    except InstagramRateLimitError as exc:
        retry_after = getattr(exc, 'retry_after', 60.0) or 60.0
        countdown = max(1, int(math.ceil(retry_after)))
        logger.warning("Reels joylash rate limit tufayli kechiktirildi (link_id=%s): countdown=%ds", link_id, countdown)
        raise self.retry(exc=exc, countdown=countdown, max_retries=5)
    except InstagramPublishError as exc:
        logger.error("Reels yuklashda xatolik (link_id=%s): %s", link_id, mask_sensitive_data(str(exc)))
        err_str = str(exc)
        err_code = getattr(exc, 'error_code', None)
        err_subcode = getattr(exc, 'error_subcode', None)

        # 2207042: 24 soatlik publishing limit -> qayta urinilmaydi, foydalanuvchiga xabar beriladi
        if err_subcode == 2207042 or "2207042" in err_str:
            try:
                link = UniqueLink.objects.select_related('user').get(id=link_id)
                post, _ = Post.objects.get_or_create(link=link)
                post.status = 'failed'
                post.error = "Instagram kunlik post joylash limiti tugadi (24 soatlik limit). Ertaga qayta urinib ko'ring."
                post.save(update_fields=['status', 'error'])
                # Kunlik limit to'lganda link failed bo'lmaydi, ertasi kuni qayta urinish uchun pending qoladi
                link.status = 'pending'
                link.save(update_fields=['status'])
                Notification.objects.create(
                    user=link.user,
                    kind='system',
                    message="Instagram hisobingizda 24 soatlik Reels joylash limiti to'ldi. Ertaga yana urinib ko'ring.",
                )
            except Exception as notify_err:
                logger.exception("2207042 post statusini saqlashda xatolik: %s", notify_err)
            return {"error": "Instagram 24 soatlik limit", "status": "failed"}

        # 1390008: Qisqa muddatli throttle -> qayta urinishga loyiq
        if err_subcode == 1390008 or "1390008" in err_str:
            raise self.retry(exc=exc, countdown=60)

        # 4, 17, 613, 9, 341: Akkaunt/App rate limit -> qayta urinma, akkauntni to'xtatib tur
        if (err_code in {4, 9, 17, 341, 613}) or ("1349210" in err_str or "Application request limit" in err_str):
            try:
                link = UniqueLink.objects.select_related('user').get(id=link_id)
                r = get_redis_client()
                r.set(f"{{ig_rate}}:acc:{link.user_id}:paused", "rate_limit", ex=600)
            except Exception:
                pass
            return {"error": "Rate limit oshdi. Akkaunt keyingi aylanishga qoldirildi.", "status": "queued"}

        if isinstance(exc, InstagramNetworkError):
            raise self.retry(exc=exc)
        return {"error": mask_sensitive_data(str(exc)), "status": "failed"}
    except Exception as exc:
        logger.exception("Kutilmagan xatolik (link_id=%s): %s", link_id, mask_sensitive_data(str(exc)))
        raise self.retry(exc=exc)


# Container holatini tekshirish oraliqlari (soniya). Oldin worker shu vaqtni time.sleep bilan
# band qilib o'tirardi (max ~90 s). Endi har tekshiruv orasida slot boshqa vazifalarga bo'sh.
FINALIZE_DELAYS = [2, 3, 5, 8, 10]
FINALIZE_MAX_WAIT_SECONDS = 300


def _finalize_countdown(attempt: int) -> int:
    return FINALIZE_DELAYS[min(attempt, len(FINALIZE_DELAYS) - 1)]


def _finalize_retries_for(max_wait: int) -> int:
    """Jami kutish max_wait soniyaga yetishi uchun nechta retry kerakligi (2+3+5+8+10+10+...)."""
    retries, waited = 0, 0
    while waited < max_wait:
        waited += _finalize_countdown(retries)
        retries += 1
    return retries


FINALIZE_MAX_RETRIES = _finalize_retries_for(FINALIZE_MAX_WAIT_SECONDS)


@shared_task(bind=True, max_retries=FINALIZE_MAX_RETRIES)
def finalize_reels_publish_task(self, post_id: int):
    """Container FINISHED bo'lsa nashr qiladi, aks holda o'zini countdown bilan qayta rejalashtiradi."""
    from celery.exceptions import MaxRetriesExceededError
    attempt = self.request.retries
    try:
        post = finalize_reels_publish(post_id)
    except Post.DoesNotExist:
        logger.warning("finalize_reels_publish_task: post topilmadi id=%s", post_id)
        return {"status": "missing"}
    except InstagramRateLimitError as exc:
        countdown = max(1, int(math.ceil(getattr(exc, 'retry_after', 60.0) or 60.0)))
        raise self.retry(exc=exc, countdown=countdown)
    except InstagramPublishError as exc:
        logger.error("Reels nashr qilinmadi (post_id=%s): %s", post_id, mask_sensitive_data(str(exc)))
        return {"post_id": post_id, "status": "failed"}

    if post is None:
        try:
            raise self.retry(countdown=_finalize_countdown(attempt + 1))
        except MaxRetriesExceededError:
            post = Post.objects.select_related('link').get(id=post_id)
            post.status = 'failed'
            post.error = f"Reels videosini qayta ishlash vaqti tugadi (maksimal {FINALIZE_MAX_WAIT_SECONDS} soniya kutildi)."
            post.save(update_fields=['status', 'error'])
            post.link.status = 'failed'
            post.link.save(update_fields=['status'])
            return {"post_id": post_id, "status": "failed"}

    logger.info("Reels muvaffaqiyatli nashr qilindi: post_id=%s, media_id=%s (%d ta tekshiruv)", post.id, post.ig_media_id, attempt + 1)
    # Yangi chiqqan post statistikasini 15 soniyadan so'ng birinchi marta tekshirish
    check_post_metrics_task.apply_async(args=[post.id], countdown=15)
    return {"post_id": post.id, "ig_media_id": post.ig_media_id, "status": post.status}


@shared_task
def refresh_publishing_limit_task(user_id: int):
    """Instagram kunlik joylash limitini fonda so'rab, Redis keshga yozadi (web so'rovlari faqat keshdan o'qiydi)."""
    user = InstagramUser.objects.filter(id=user_id).first()
    if user:
        check_content_publishing_limit(user)


@shared_task(bind=True, max_retries=5, default_retry_delay=60)
def check_post_metrics_task(self, post_id: int):
    """
    Bitta post uchun Instagram metrikalarini (views, likes, comments) yangilaydi.
    So'rov yuborishdan oldin Redis umumiy tezlik cheklagichidan ruxsat oladi.
    """
    logger.info("Post statistikasini tekshirish boshlandi: post_id=%s", post_id)
    try:
        post = Post.objects.select_related('link__user').get(id=post_id)
    except Post.DoesNotExist:
        logger.warning("Post topilmadi: post_id=%s", post_id)
        return {"error": f"Post #{post_id} topilmadi"}

    # Akkaunt ID (agar bog'langan bo'lsa)
    account_id = None
    if post.link and post.link.user_id:
        account_id = post.link.user_id

    # 1. Tezlik cheklagichdan ruxsat so'rash (barcha workerlar uchun umumiy)
    allowed, retry_after, reason = rate_limiter.acquire(account_id=account_id)
    if not allowed:
        logger.info(
            "Rate limit cheklovi (%s): post_id=%s, account_id=%s uchun %.2fs kutiladi",
            reason, post_id, account_id, retry_after
        )
        countdown = max(1, int(math.ceil(retry_after)))
        # Ruxsat bo'lmasa, vazifa xato hisoblanmasin va post statusi o'zgarmasin:
        # qisqa kechiktirib qayta navbatga qo'yilsin
        raise self.retry(countdown=countdown, max_retries=5)

    try:
        updated_post = update_post_metrics(post)
        logger.info(
            "Post statistikasi yangilandi: post_id=%s, views=%s, likes=%s, comments=%s, status=%s",
            updated_post.id,
            updated_post.views,
            updated_post.likes,
            updated_post.comments_count,
            updated_post.status,
        )
        return {
            "post_id": updated_post.id,
            "views": updated_post.views,
            "likes": updated_post.likes,
            "comments_count": updated_post.comments_count,
            "status": updated_post.status,
        }
    except InstagramRateLimitError as exc:
        rate_limiter.trigger_backoff(duration_seconds=60)
        err_code = getattr(exc, 'error_code', None)
        err_subcode = getattr(exc, 'error_subcode', None)

        if err_subcode == 1390008:
            logger.info("Qisqa muddatli throttle (1390008) aniqlandi, 60s dan keyin qayta uriniladi (post_id=%s)", post_id)
            raise self.retry(countdown=60, max_retries=5)

        if err_code in {4, 9, 17, 341, 613}:
            if account_id:
                try:
                    r = get_redis_client()
                    r.set(f"{{ig_rate}}:acc:{account_id}:paused", "rate_limit", ex=600)
                except Exception:
                    pass
            post.next_check_at = timezone.now() + timedelta(minutes=10)
            post.save(update_fields=['next_check_at'])
            logger.warning(
                "Akkaunt rate limit tufayli to'xtatildi (post_id=%s, account_id=%s): keyingi aylanishga qoldirildi",
                post_id, account_id
            )
            return {"rate_limited": True, "account_paused": True}

        logger.warning(
            "Instagram rate limit xatosi (post_id=%s): vazifa 60 soniyaga kechiktirildi",
            post_id,
        )
        raise self.retry(countdown=60, max_retries=5)
    except InstagramMetricsError as exc:
        logger.warning("Post statistikasini olishda xatolik (post_id=%s): %s", post_id, mask_sensitive_data(str(exc)))
        if isinstance(exc, InstagramNetworkError):
            raise self.retry(exc=exc)
        return {"error": mask_sensitive_data(str(exc)), "status": "failed"}
    except Exception as exc:
        logger.exception("Kutilmagan xatolik post statistikasini tekshirishda (post_id=%s): %s", post_id, mask_sensitive_data(str(exc)))
        raise self.retry(exc=exc)


from celery.exceptions import SoftTimeLimitExceeded

@shared_task(bind=True, max_retries=2, default_retry_delay=30, acks_late=True, reject_on_worker_lost=True, time_limit=600, soft_time_limit=540)
def check_users_chunk_task(self, user_ids: list[int]):
    """
    Foydalanuvchilar paketi (chunk) uchun postlar statistikasini parallel tekshiruvchi task.
    1. Chunkdagi barcha postlar bitta SQL so'rovda olinadi (select_related('link__user')).
    2. Har bir user alohida try/except da: bitta user xatosi boshqalarga ta'sir qilmaydi.
    3. Rate limiter (account va global) tekshiriladi: limitga urilsa task kutib turmaydi (sleep yo'q),
       o'sha userni keyingi aylanishga qoldiradi.
    4. Barcha o'zgarishlar to'planib, bulk_save_posts_metrics orqali bitta SQL so'rovda saqlanadi.
    """
    if not user_ids:
        return {"processed_users": 0, "updated_posts": 0}

    logger.info("Chunk tekshiruvi boshlandi: %d ta user", len(user_ids))

    posts = list(
        Post.objects.filter(
            link__user_id__in=user_ids,
            status__in=['published', 'verified'],
        )
        .select_related('link__user', 'link__user__user')
        .prefetch_related('prizes')
        .order_by('id')
    )

    user_posts_map = {}
    for p in posts:
        uid = p.link.user_id if p.link else None
        if uid:
            user_posts_map.setdefault(uid, []).append(p)

    now = timezone.now()
    updates_to_save = []
    processed_users = 0

    try:
        for uid in user_ids:
            user_posts = user_posts_map.get(uid, [])
            if not user_posts:
                continue

            user = user_posts[0].link.user
            if not user.access_token or user.status != 'connected':
                for p in user_posts:
                    updates_to_save.append({
                        'post': p,
                        'error': "Foydalanuvchi akkaunti ulanmagan yoki token mavjud emas.",
                        'metrics': None,
                    })
                continue

            processed_users += 1
            try:
                if is_simulated_mode(user.access_token):
                    for p in user_posts:
                        p.last_checked_at = now
                        p.next_check_at = calculate_next_check(p, now=now)
                        p.save(update_fields=['last_checked_at', 'next_check_at'])
                        check_and_award_prizes(p)
                    continue

                client = get_instagram_client()

                # (A) /me/media orqali bir so'rovda like, comment va mavjudlikni olish (pagination bilan)
                allowed, retry_after, reason = rate_limiter.acquire(account_id=user.id, requests_count=1)
                if not allowed:
                    countdown = max(1, int(math.ceil(retry_after)))
                    for p in user_posts:
                        p.next_check_at = now + timedelta(seconds=countdown)
                        p.save(update_fields=['next_check_at'])
                    continue

                media_map = {}
                pagination_completed = True
                try:
                    media_list, pagination_completed = client.list_recent_media(
                        access_token=user.access_token,
                        limit=25,
                        return_paging_info=True,
                    )
                    for m in media_list:
                        mid = str(m.get('id') or '')
                        if mid:
                            media_map[mid] = m
                except TokenInvalid as exc:
                    user.status = 'needs_reauth'
                    user.save(update_fields=['status'])
                    for p in user_posts:
                        updates_to_save.append({
                            'post': p,
                            'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                            'metrics': None,
                        })
                    continue
                except InstagramRateLimitError as exc:
                    rate_limiter.trigger_backoff(duration_seconds=60)
                    logger.warning("Instagram rate limit (user_id=%s): surildi", user.id)
                    for p in user_posts:
                        p.next_check_at = now + timedelta(minutes=1)
                        p.save(update_fields=['next_check_at'])
                    continue
                except Exception as list_exc:
                    logger.warning("list_recent_media da xatolik (user_id=%s): %s", user.id, mask_sensitive_data(str(list_exc)))
                    pass

                # (B) Har bir post uchun metrikani yangilash
                for i, p in enumerate(user_posts):
                    allowed, retry_after, reason = rate_limiter.acquire(account_id=user.id, requests_count=1)
                    if not allowed:
                        countdown = max(1, int(math.ceil(retry_after)))
                        for remaining_p in user_posts[i:]:
                            remaining_p.next_check_at = now + timedelta(seconds=countdown)
                            remaining_p.save(update_fields=['next_check_at'])
                        break  # Shu userning qolgan postlari surildi, keyingi userga o'tamiz

                    if p.ig_media_id in media_map:
                        media_item = media_map[p.ig_media_id]
                        likes = int(media_item.get('like_count', p.likes) or 0)
                        comments = int(media_item.get('comments_count', p.comments_count) or 0)

                        views = p.views
                        try:
                            insights = client.get_media_insights(access_token=user.access_token, media_id=p.ig_media_id)
                            views = int(insights.get('views', 0) or 0)
                        except TokenInvalid as exc:
                            user.status = 'needs_reauth'
                            user.save(update_fields=['status'])
                            updates_to_save.append({
                                'post': p,
                                'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                'metrics': None,
                            })
                            for remaining_p in user_posts[i+1:]:
                                updates_to_save.append({
                                    'post': remaining_p,
                                    'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                    'metrics': None,
                                })
                            break
                        except InstagramRateLimitError as exc:
                            rate_limiter.trigger_backoff(duration_seconds=60)
                            p.next_check_at = now + timedelta(minutes=1)
                            p.save(update_fields=['next_check_at'])
                            for remaining_p in user_posts[i+1:]:
                                remaining_p.next_check_at = now + timedelta(minutes=1)
                                remaining_p.save(update_fields=['next_check_at'])
                            break
                        except Exception as ins_exc:
                            try:
                                # Insights xatosi (masalan, API vaqtincha xatosi), zaxira metod bilan ko'ramiz
                                fallback_m = fetch_post_metrics_from_instagram(p.ig_media_id, user.access_token, post_id=p.id)
                                views = fallback_m.get('views', p.views)
                                likes = fallback_m.get('likes', likes)
                                comments = fallback_m.get('comments_count', comments)
                            except TokenInvalid as fallback_exc:
                                user.status = 'needs_reauth'
                                user.save(update_fields=['status'])
                                updates_to_save.append({
                                    'post': p,
                                    'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                    'metrics': None,
                                })
                                for remaining_p in user_posts[i+1:]:
                                    updates_to_save.append({
                                        'post': remaining_p,
                                        'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                        'metrics': None,
                                    })
                                break
                            except InstagramRateLimitError as fallback_exc:
                                rate_limiter.trigger_backoff(duration_seconds=60)
                                p.next_check_at = now + timedelta(minutes=1)
                                p.save(update_fields=['next_check_at'])
                                for remaining_p in user_posts[i+1:]:
                                    remaining_p.next_check_at = now + timedelta(minutes=1)
                                    remaining_p.save(update_fields=['next_check_at'])
                                break
                            except Exception:
                                pass

                        updates_to_save.append({
                            'post': p,
                            'metrics': {
                                'likes': likes,
                                'comments_count': comments,
                                'views': views,
                            },
                        })
                    else:
                        # Post Instagram ro'yxatida topilmadi:
                        # /me/media ro'yxatida yo'qligi o'chirilganlik isboti emas (pagination, kechikish).
                        # To'g'ridan-to'g'ri GET /{media_id} qilinadi va ketma-ket bir necha marta topilmasa deleted qo'yiladi.
                        try:
                            metrics = fetch_post_metrics_from_instagram(p.ig_media_id, user.access_token, post_id=p.id)
                            updates_to_save.append({
                                'post': p,
                                'metrics': metrics,
                            })
                        except InstagramRateLimitError as exc:
                            rate_limiter.trigger_backoff(duration_seconds=60)
                            p.next_check_at = now + timedelta(minutes=1)
                            p.save(update_fields=['next_check_at'])
                            for remaining_p in user_posts[i+1:]:
                                remaining_p.next_check_at = now + timedelta(minutes=1)
                                remaining_p.save(update_fields=['next_check_at'])
                            break
                        except InstagramMetricsError as exc:
                            error_type = getattr(exc, 'error_type', None)
                            if exc.is_deleted or error_type == InstagramErrorType.MEDIA_NOT_FOUND:
                                if not register_media_missing(p, now=now):
                                    continue
                                updates_to_save.append({
                                    'post': p,
                                    'status': 'deleted',
                                    'deleted_detected_at': now,
                                    'error': "Instagram'dan post o'chirilgan.",
                                    'metrics': None,
                                })
                            elif error_type == InstagramErrorType.PERMISSION_DENIED or error_type == InstagramErrorType.TOKEN_INVALID or exc.is_auth_error:
                                user.status = 'needs_reauth'
                                user.save(update_fields=['status'])
                                updates_to_save.append({
                                    'post': p,
                                    'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                    'metrics': None,
                                })
                                for remaining_p in user_posts[i+1:]:
                                    updates_to_save.append({
                                        'post': remaining_p,
                                        'error': "Instagram tokeni yaroqsiz (needs_reauth).",
                                        'metrics': None,
                                    })
                                break
                            elif isinstance(exc, InstagramNetworkError) or error_type == InstagramErrorType.SERVER_ERROR:
                                p.next_check_at = now + timedelta(minutes=2)
                                p.save(update_fields=['next_check_at'])
                            else:
                                updates_to_save.append({
                                    'post': p,
                                    'error': mask_sensitive_data(str(exc)),
                                    'metrics': None,
                                })
                        except Exception as post_exc:
                            logger.warning("Post tekshirishda xatolik (post_id=%s): %s", p.id, mask_sensitive_data(str(post_exc)))
                            p.next_check_at = now + timedelta(minutes=5)
                            p.save(update_fields=['next_check_at'])

            except Exception as user_exc:
                logger.exception("User tekshirishda kutilmagan xatolik (user_id=%s): %s", user.id, mask_sensitive_data(str(user_exc)))
                continue
    except SoftTimeLimitExceeded:
        logger.warning("SoftTimeLimitExceeded: Chunk task vaqti tugamoqda, hozirgacha olingan ma'lumotlarni saqlaymiz.")
        pass

    # 3. To'plangan natijalarni bulk tarzda bazaga saqlash
    save_result = {}
    if updates_to_save:
        save_result = bulk_save_posts_metrics(updates_to_save)

    logger.info(
        "Chunk tekshiruvi yakunlandi: %d ta user qayta ishlandi, %d ta post bulk yangilandi",
        processed_users, save_result.get('updated_posts_count', 0)
    )

    try:
        r_chunk = get_redis_client()
        r_chunk.incr("dry_run:sim:counters:completed_chunks")
    except Exception:
        pass

    return {
        "processed_users": processed_users,
        "save_result": save_result,
    }


@shared_task
def check_all_due_posts_task():
    """
    next_check_at vaqti kelgan barcha faol (published/verified) postlarning userlarini aniqlaydi,
    userlardan iborat chunklarga bo'lib, Celery group orqali parallel tekshirishga yuboradi.
    Redis lock orqali Celery Beat ning parallel ustma-ust tushishi oldi olinadi.
    """
    lock_key = "lock:celery_beat:check_all_due_posts"
    r = None
    try:
        r = get_redis_client()
        acquired = r.set(lock_key, "running", nx=True, ex=300)
        if not acquired:
            logger.info("Oldingi check_all_due_posts_task hali davom etmoqda, yangi aylanish o'tkazib yuborildi.")
            return 0
    except Exception as redis_exc:
        logger.warning("Redis lock olishda xatolik (davom ettiriladi): %s", redis_exc)

    try:
        now = timezone.now()
        batch_size = getattr(settings, 'CHECK_BATCH_SIZE', 1000)
        max_to_dispatch = getattr(settings, 'MAX_POSTS_PER_RUN', 50000)
        user_chunk_size = getattr(settings, 'CHECK_USER_CHUNK_SIZE', 100)

        total_post_ids = []
        total_user_ids = []

        while len(total_post_ids) < max_to_dispatch:
            limit = min(batch_size, max_to_dispatch - len(total_post_ids))
            with transaction.atomic():
                due_posts = list(
                    Post.objects.select_for_update(skip_locked=True)
                    .filter(
                        models.Q(status__in=['published', 'verified']),
                        models.Q(next_check_at__lte=now) | models.Q(next_check_at__isnull=True),
                        link__user__status='connected',
                    )
                    .order_by('next_check_at')
                    .values_list('id', 'link__user_id')[:limit]
                )
                if not due_posts:
                    break

                post_ids = [p[0] for p in due_posts]
                user_ids = [p[1] for p in due_posts if p[1]]

                # Workerlar qayta ishlayotganda boshqa beat aylanishi olib ketmasligi uchun 2 soatga suramiz
                Post.objects.filter(id__in=post_ids).update(next_check_at=now + timedelta(hours=2))
                total_post_ids.extend(post_ids)
                total_user_ids.extend(user_ids)

        if not total_post_ids:
            return 0

        unique_user_ids = list(dict.fromkeys(total_user_ids))
        chunks = [unique_user_ids[i:i + user_chunk_size] for i in range(0, len(unique_user_ids), user_chunk_size)]

        if r:
            try:
                r.set("dry_run:sim:counters:total_chunks", len(chunks))
                r.set("dry_run:sim:counters:completed_chunks", 0)
            except Exception:
                pass

        job = group(check_users_chunk_task.s(chunk) for chunk in chunks)
        job.apply_async()

        logger.info(
            "Vaqti yetgan postlar tekshiruvi: %d ta post, %d ta user, %d ta chunk guruhiga bo'lib yuborildi",
            len(total_post_ids), len(unique_user_ids), len(chunks)
        )
        return len(total_post_ids)
    finally:
        if r:
            try:
                r.delete(lock_key)
            except Exception:
                pass


@shared_task
def verify_post_ai_task(post_id: int):
    """
    Berilgan post uchun fon rejimida AI audio va matn tekshiruvini amalga oshiradi.
    """
    try:
        from .ai_verifier import process_and_verify_post_ai
        post = Post.objects.select_related('link__video', 'link__user').get(id=post_id)
        return process_and_verify_post_ai(post)
    except Post.DoesNotExist:
        logger.warning("verify_post_ai_task: Post topilmadi id=%s", post_id)
        return None
    except Exception as exc:
        logger.exception("verify_post_ai_task da xatolik (post_id=%s): %s", post_id, exc)
        return None


@shared_task
def refresh_expiring_tokens_task():
    """
    Muddati 14 kun ichida tugaydigan bog'langan Instagram akkauntlari tokenlarini avtomatik yangilaydi.
    """
    threshold = timezone.now() + timedelta(days=14)
    expiring_users = InstagramUser.objects.filter(
        status='connected',
        token_expires_at__lte=threshold,
    ).exclude(access_token__isnull=True).exclude(access_token='')

    refreshed_count = 0
    failed_count = 0

    for user in expiring_users:
        success = refresh_user_token(user)
        if success:
            refreshed_count += 1
        else:
            failed_count += 1

    logger.info("Tokenlarni yangilash yakunlandi: muvaffaqiyatli=%d, xato=%d", refreshed_count, failed_count)
    return {"refreshed_count": refreshed_count, "failed_count": failed_count}


@shared_task(bind=True, max_retries=1, default_retry_delay=10)
def process_video_task(self, video_id: int):
    """
    Celery vazifasi: Yuklangan videoni tekshiradi va kerak bo'lsa 9:16 formatga o'tkazadi.
    1. Davomiylikni tekshiradi (3 - 90 soniya).
    2. Nisbat 9:16 bo'lmasa, ffmpeg yordamida blur-fonli 1080x1920 MP4 ga o'tkazadi.
    3. Natijaga ko'ra Video.status ('ready' yoki 'failed') ni yangilaydi.
    """
    logger.info("Video konvertatsiya vazifasi boshlandi: video_id=%s", video_id)
    try:
        from .models import Video
        video = Video.objects.get(id=video_id)
    except Video.DoesNotExist:
        logger.warning("Video topilmadi: video_id=%s", video_id)
        return {"error": f"Video #{video_id} topilmadi"}

    video.status = 'processing'
    video.processing_error = None
    video.save(update_fields=['status', 'processing_error'])

    try:
        success, error_msg = process_video_file(video)
        if success:
            video.status = 'ready'
            video.processing_error = None
            video.save(update_fields=['status', 'processing_error'])
            logger.info("Video tayyor holatga keltirildi: video_id=%s", video_id)
            return {"status": "ready", "video_id": video_id}
        else:
            video.status = 'failed'
            video.processing_error = error_msg
            video.save(update_fields=['status', 'processing_error'])
            logger.error("Video tayyorlashda xatolik: video_id=%s, xato=%s", video_id, error_msg)
            return {"status": "failed", "error": error_msg}
    except Exception as exc:
        logger.exception("Kutilmagan xatolik videoni qayta ishlashda: video_id=%s", video_id)
        video.status = 'failed'
        video.processing_error = f"Kutilmagan xatolik: {exc}"
        video.save(update_fields=['status', 'processing_error'])
        return {"status": "failed", "error": str(exc)}


# Bir user uchun navbatda faqat bitta sinxronizatsiya turadi. Oldin sync_recent_active_users_task
# har 5 daqiqada hamma faol userlarni qayta navbatga qo'yardi: 20k faol userda 5 daqiqada +20k vazifa,
# worker ~4,5k bajaradi, navbat cheksiz o'sib (116k) statistika tekshiruvlarini ham to'sib qo'yardi.
SYNC_PENDING_TTL = 30 * 60


def _sync_pending_key(user_id: int) -> str:
    return f"sync:pending:{user_id}"


def enqueue_user_sync(user_id: int) -> bool:
    """sync_user_media_task ni navbatga qo'yadi, agar shu user uchun allaqachon navbatda bo'lmasa."""
    try:
        if not get_redis_client().set(_sync_pending_key(user_id), "1", nx=True, ex=SYNC_PENDING_TTL):
            return False
    except Exception as exc:
        logger.debug("sync pending kalitini qo'yib bo'lmadi (user_id=%s): %s", user_id, exc)
    sync_user_media_task.delay(user_id)
    return True


def _clear_sync_pending(user_id: int) -> None:
    try:
        get_redis_client().delete(_sync_pending_key(user_id))
    except Exception:
        pass


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def sync_user_media_task(self, user_id: int):
    """
    Foydalanuvchi Instagram medialarini (Reels) sinxronizatsiya qiluvchi Celery vazifasi.
    Xatolik bo'lsa 30 soniya oraliq bilan ko'pi bilan 3 marta qayta urinadi.
    """
    logger.info("Foydalanuvchi medialarini sinxronizatsiya qilish boshlandi: user_id=%s", user_id)
    try:
        result = _sync_user_media(self, user_id)
    except Retry:
        raise  # qayta urinish navbatda turibdi: pending kaliti saqlanadi
    except BaseException:
        _clear_sync_pending(user_id)  # yakuniy xato: keyingi aylanishda qayta navbatga qo'yilsin
        raise
    _clear_sync_pending(user_id)
    return result


def _sync_user_media(self, user_id: int):
    try:
        user = InstagramUser.objects.get(id=user_id)
    except InstagramUser.DoesNotExist:
        logger.warning("InstagramUser topilmadi: user_id=%s", user_id)
        return {"error": f"InstagramUser #{user_id} topilmadi"}

    if not user.access_token or user.status == 'needs_reauth':
        logger.info("Foydalanuvchi tokeni mavjud emas yoki 'needs_reauth': user_id=%s", user_id)
        return {"status": "skipped", "reason": "no_token_or_needs_reauth"}

    # 1. Tezlik cheklagichdan ruxsat so'rash (bitta akkaunt soatiga 200 so'rovdan oshsa, xato bermasdan kutadi)
    allowed, retry_after, reason = rate_limiter.acquire(account_id=user.id)
    if not allowed:
        logger.info(
            "Rate limit cheklovi (%s): user_id=%s uchun %.2fs kutiladi",
            reason, user_id, retry_after
        )
        countdown = max(1, int(math.ceil(retry_after)))
        raise self.retry(countdown=countdown, max_retries=None)

    try:
        result = sync_user_media(user)
        logger.info("Foydalanuvchi medialari sinxronizatsiya qilindi: user_id=%s, natija=%s", user_id, result)
        return result
    except InstagramNetworkError as exc:
        logger.warning("sync_user_media_task tarmoq xatosi (user_id=%s): %s", user_id, mask_sensitive_data(str(exc)))
        raise self.retry(exc=exc, countdown=30)
    except TokenInvalid as exc:
        logger.warning("sync_user_media_task da token yaroqsiz (user_id=%s): %s", user_id, exc)
        user.status = 'needs_reauth'
        user.save(update_fields=['status'])
        return {"status": "needs_reauth", "error": str(exc)}
    except Exception as exc:
        logger.exception("Kutilmagan xatolik sync_user_media_task da (user_id=%s): %s", user_id, mask_sensitive_data(str(exc)))
        raise self.retry(exc=exc, countdown=30)


@shared_task
def sync_recent_active_users_task():
    """
    Har 5 daqiqada ishga tushadi:
    Oxirgi 48 soat ichida faol bo'lgan (link olgan, ro'yxatdan o'tgan yoki posti bor)
    barcha ulangan foydalanuvchilar uchun sync_user_media_task vazifalarini ishga tushiradi.
    Foydalanuvchi o'zi Instagramda joylagan postni 5-10 daqiqada topishni kafolatlaydi.
    """
    threshold = timezone.now() - timedelta(hours=48)
    user_ids = list(
        InstagramUser.objects.filter(
            status='connected',
            links__post__isnull=False,
        ).filter(
            models.Q(links__post__posted_at__gte=threshold) |
            models.Q(links__post__last_synced_at__gte=threshold) |
            models.Q(links__created_at__gte=threshold)
        ).exclude(access_token__isnull=True).exclude(access_token='')
        .values_list('id', flat=True)
        .distinct()
    )

    queued = sum(1 for uid in user_ids if enqueue_user_sync(uid))

    logger.info("Faol foydalanuvchilar medialari sinxronizatsiyaga yuborildi: %d ta (%d tasi allaqachon navbatda)", queued, len(user_ids) - queued)
    return queued


@shared_task
def sync_other_users_task():
    """
    Har soatda ishga tushadi:
    Oxirgi 48 soatda faol bo'lmagan qolgan barcha ulangan foydalanuvchilar
    uchun sync_user_media_task vazifalarini ishga tushiradi.
    """
    threshold = timezone.now() - timedelta(hours=48)
    recent_user_ids = set(
        InstagramUser.objects.filter(
            status='connected',
            links__post__isnull=False,
        ).filter(
            models.Q(links__post__posted_at__gte=threshold) |
            models.Q(links__post__last_synced_at__gte=threshold) |
            models.Q(links__created_at__gte=threshold)
        ).exclude(access_token__isnull=True).exclude(access_token='')
        .values_list('id', flat=True)
    )

    other_user_ids = list(
        InstagramUser.objects.filter(status='connected')
        .exclude(access_token__isnull=True)
        .exclude(access_token='')
        .exclude(id__in=recent_user_ids)
        .values_list('id', flat=True)
        .distinct()
    )

    queued = sum(1 for uid in other_user_ids if enqueue_user_sync(uid))

    logger.info("Qolgan foydalanuvchilar sinxronizatsiyaga yuborildi: %d ta (%d tasi allaqachon navbatda)", queued, len(other_user_ids) - queued)
    return queued


