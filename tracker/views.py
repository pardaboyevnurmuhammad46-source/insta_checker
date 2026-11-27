import base64
import hashlib
import hmac
import json
import logging
import secrets
import urllib.parse
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.db import IntegrityError, connection, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import instagram
from .models import InstagramAccount, Post, UniqueLink
from .tasks import publish_post

logger = logging.getLogger(__name__)

PROFESSIONAL = ('BUSINESS', 'MEDIA_CREATOR', 'CREATOR')


def health(request):
    with connection.cursor() as c:
        c.execute('SELECT 1')
    return HttpResponse('ok')


def privacy(request):
    return render(request, 'tracker/privacy.html')


def _error(request, text, status=400):
    return render(request, 'tracker/message.html', {'text': text, 'error': True}, status=status)



# instagram outh
def oauth_url(state: dict) -> str:
    signed = signing.dumps(state, salt='ig-oauth')
    if instagram.is_fake():
        return f'/oauth/callback/?code=fake&state={urllib.parse.quote(signed)}'
    return instagram.auth_url(signed)

# frontentga qaytish
def _back(state: dict, **params) -> str:
    base = f"/l/{state['link']}" if state.get('link') else '/dashboard'
    return f'{base}?{urllib.parse.urlencode(params)}' if params else base


def instagram_reconnect(request, signed):
    # token eskirgan userga yuborilgan qayta ulash havolasi
    try:
        user_id = signing.loads(signed, salt='ig-reconnect', max_age=7 * 24 * 3600)['u']
    except (signing.BadSignature, KeyError):
        return _error(request, 'havola eskirgan')
    return redirect(oauth_url({'u': user_id}))


def instagram_callback(request):
    try:
        state = signing.loads(request.GET.get('state', ''), salt='ig-oauth', max_age=900)
    except signing.BadSignature:
        return _error(request, 'havola eskirgan, qaytadan ochib koring')
    if request.GET.get('error'):
        return redirect(_back(state, error='Instagram ruxsat bermadi'))

    if state.get('link'):
        link = UniqueLink.objects.select_related('user').filter(token=state['link']).first()
        if not link:
            return redirect(_back(state))  # sahifaning o'zi "link noto'g'ri" deydi
        user = link.user
    else:
        user = User.objects.filter(pk=state.get('u')).first()
        if not user:
            return _error(request, 'user topilmadi', status=404)

    try:
        tok = instagram.exchange_code(request.GET.get('code', ''))
        profile = instagram.get_profile(tok['access_token'])
    except (instagram.InstagramError, KeyError) as exc:
        logger.warning('OAuth xatosi: %s', exc)
        return redirect(_back(state, error="Instagramni ulab bo'lmadi, qaytadan urinib ko'ring"))

    if profile['account_type'] not in PROFESSIONAL:
        return redirect(_back(state, error="Akkauntingiz shaxsiy. Instagram sozlamalaridan Business yoki "
                                           "Creator akkauntga o'tkazib, qayta urinib ko'ring"))

    ig_user_id = profile['user_id'] or tok['user_id']
    # instagramdan ruxsat bergan boshqsa odamga malumotlarini kochirish
    other = InstagramAccount.objects.filter(ig_user_id=ig_user_id).exclude(user=user).select_related('user').first()
    if other:
        logger.warning('instagram @%s user %s dan %s ga kochirildi', other.username, other.user, user)
        other.delete()

    InstagramAccount.objects.update_or_create(user=user, defaults={
        'ig_user_id': ig_user_id,
        'username': profile['username'],
        'account_type': profile['account_type'],
        'access_token': tok['access_token'],
        'token_expires_at': timezone.now() + timedelta(seconds=tok['expires_in']),
        'status': 'connected',
        'followers_count': profile['followers_count'],
        'profile_picture_url': profile.get('profile_picture_url') or '',
    })

    if state.get('link'):
        if link.used_at is None and link.expires_at >= timezone.now():
            create_post(link)  # ulangan zahoti joylash boshlanadi
        return redirect(_back(state))
    return redirect(_back(state, instagram='connected'))

# bitta link bitta post
def create_post(link):
    try:
        with transaction.atomic():
            link = UniqueLink.objects.select_for_update().get(pk=link.pk)
            if link.used_at:
                return Post.objects.get(link=link)
            video = link.video
            if video.status == 'failed':
                raise ValueError(video.error or 'Video yaroqsiz')
            # video hali tayyorlanayotgan bo'lsa prepare_video tugagach o'zi joylaydi
            ready = video.status == 'ready'
            post = Post.objects.create(user_id=link.user_id, video=video, link=link, caption=link.caption,
                                       status='pending' if ready else 'preparing')
            link.used_at = timezone.now()
            link.save(update_fields=['used_at'])
            if ready:
                transaction.on_commit(lambda: publish_post.delay(post.pk))
            return post
    except IntegrityError:
        return Post.objects.get(link=link)


# ---------- meta talab qilgan callbacklar ----------

def _parse_signed_request(raw: str) -> dict | None:
    try:
        sig, payload = raw.split('.', 1)
        pad = lambda s: s + '=' * (-len(s) % 4)  # noqa: E731
        expected = hmac.new(settings.INSTAGRAM_APP_SECRET.encode(), payload.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(base64.urlsafe_b64decode(pad(sig)), expected):
            return None
        return json.loads(base64.urlsafe_b64decode(pad(payload)))
    except (ValueError, TypeError):
        return None


@csrf_exempt
@require_POST
def instagram_deauthorize(request):
    data = _parse_signed_request(request.POST.get('signed_request', ''))
    if data and data.get('user_id'):
        InstagramAccount.objects.filter(ig_user_id=str(data['user_id'])).delete()
    return JsonResponse({'ok': True})


@csrf_exempt
@require_POST
def instagram_data_deletion(request):
    data = _parse_signed_request(request.POST.get('signed_request', ''))
    if not data or not data.get('user_id'):
        return JsonResponse({'error': 'invalid signed_request'}, status=400)
    InstagramAccount.objects.filter(ig_user_id=str(data['user_id'])).delete()
    code = secrets.token_hex(8)
    return JsonResponse({'url': f'{settings.PUBLIC_BASE_URL}/privacy/', 'confirmation_code': code})
