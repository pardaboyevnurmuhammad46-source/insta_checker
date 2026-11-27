import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Post, Prize

logger = logging.getLogger(__name__)

# THRESHOLDS = [500, 1000, 5000]
THRESHOLDS = sorted(settings.PRIZE_MILESTONES)


def next_check_time(post: Post, now=None):

    now = now or timezone.now()
    age = now - (post.published_at or now)
    if age < timedelta(days=2):
        step = timedelta(hours=1)
    elif age < timedelta(days=14):
        step = timedelta(hours=6)
    elif age < timedelta(days=60):
        step = timedelta(days=1)
    else:
        step = timedelta(days=7)
    return now + step


def award_prizes(post: Post) -> list[Prize]:
    if post.status != 'published':
        return []
    # if post.passed is False:
    #     return []  # eski: AI hali tekshirmagan (yoki xato bergan) videoga ham sovg'a berilardi
    if settings.PRIZE_REQUIRE_AI_PASS and post.passed is not True:
        from .models import AiConfig
        if AiConfig.get().enabled:
            return []
    elif post.passed is False:
        return []
    from .tasks import send_prize_notification

    new = []
    for threshold in THRESHOLDS:
        if post.views < threshold:
            continue
        try:
            with transaction.atomic():
                prize, created = Prize.objects.get_or_create(
                    post=post, threshold=threshold, defaults={'user_id': post.user_id},
                )
        except IntegrityError:
            continue
        if created:
            new.append(prize)
            logger.info('Sovg\'a: post=%s threshold=%s', post.pk, threshold)
            transaction.on_commit(lambda pk=prize.pk: send_prize_notification.delay(pk))
    return new
