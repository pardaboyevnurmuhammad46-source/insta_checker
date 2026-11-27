import os
import re
import secrets
from datetime import timedelta

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from . import ai, instagram
from .models import AiConfig, InstagramAccount, Post, PostStat, Prize, Topic, UniqueLink, UserProfile, Video
from .services import THRESHOLDS, award_prizes
from .tasks import prepare_video, queue_analysis
from .views import create_post, oauth_url

ALLOWED_EXT = {'.mp4', '.mov'}
LINK_BAD = "Link noto'g'ri yoki muddati tugagan"
STATUS_LABELS = dict(Post.STATUS)


# umumiy
def role(user):
    profile = getattr(user, 'profile', None)
    return 'admin' if user.is_staff or (profile and profile.role == 'admin') else 'user'


class IsAdmin(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and role(request.user) == 'admin'


class Pages(PageNumberPagination):
    page_size = 25


def paginate(request, qs, fn):
    pager = Pages()
    page = pager.paginate_queryset(qs, request)
    return pager.get_paginated_response([fn(x) for x in page])

# hamma uchun faol video
def common_video():
    return (Video.objects.filter(owner=None, is_active=True, status='ready').exclude(transcript='loadtest')
            .order_by('-created_at').first())


def video_url(video):
    return video.file.url if video and video.file else None


def post_data(p):
    account = getattr(p.user, 'instagram', None)
    return {
        'id': p.pk, 'user_id': p.user_id, 'username': p.user.username,
        'instagram_username': account.username if account else None,
        'video_url': video_url(p.video), 'permalink': p.permalink,
        'status': p.status, 'status_label': STATUS_LABELS.get(p.status, p.status),
        'published_at': p.published_at, 'deleted_at': p.deleted_at, 'created_at': p.created_at,
        'views': p.views, 'likes': p.likes, 'comments': p.comments,
        'reach': p.reach, 'shares': p.shares, 'saved': p.saved,
        'source': p.source, 'caption': p.caption,
        'ai_status': p.ai_status, 'ai_score': p.ai_score, 'ai_passed': p.ai_passed,
        'ai_override': p.ai_override, 'passed': p.passed, 'ai_error': p.ai_error,
        'last_checked_at': p.last_checked_at, 'last_error': p.last_error,
    }


def post_detail(p):
    return {**post_data(p), 'transcript': p.transcript, 'ai_result': p.ai_result,
            'ai_checked_at': p.ai_checked_at,
            'history': list(p.stats.order_by('checked_at', 'id').values('views', 'likes', 'comments', 'reach',
                                                                         'shares', 'saved', 'checked_at'))}


def posts_qs():
    return Post.objects.select_related('user', 'user__instagram', 'video')


def instagram_data(user):
    acc = InstagramAccount.objects.filter(user=user).first()
    if not acc:
        return None
    expires_soon = bool(acc.token_expires_at and acc.token_expires_at < timezone.now() + timedelta(days=7))
    return {
        'username': acc.username, 'status': acc.status, 'connected': acc.status == 'connected',
        'followers_count': acc.followers_count, 'profile_picture_url': acc.profile_picture_url,
        'token_expires_at': acc.token_expires_at, 'expires_soon': expires_soon,
    }


def link_data(link):
    return {'id': link.pk, 'url': f'{settings.PUBLIC_BASE_URL}/l/{link.token}', 'token': link.token,
            'expires_at': link.expires_at, 'used_at': link.used_at}

# jami korishlar
def views_growth(posts, days=30):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    current = dict(PostStat.objects.filter(post__in=posts, checked_at__date__lt=start)
                   .values('post_id').annotate(v=Max('views')).values_list('post_id', 'v'))
    by_day = {}
    for row in (PostStat.objects.filter(post__in=posts, checked_at__date__gte=start)
                .annotate(d=TruncDate('checked_at')).values('post_id', 'd').annotate(v=Max('views'))):
        by_day.setdefault(row['d'], []).append((row['post_id'], row['v']))
    result = []
    for i in range(days):
        day = start + timedelta(days=i)
        for post_id, v in by_day.get(day, []):
            current[post_id] = max(current.get(post_id, 0), v)
        result.append({'date': day.isoformat(), 'views': sum(current.values())})
    return result

# sovgaga yaqin qolganlar uchun
def next_prize(user):
    got = set(Prize.objects.filter(user=user).values_list('post_id', 'threshold'))
    best = None
    for p in Post.objects.filter(user=user, status='published').only('id', 'views'):
        for t in THRESHOLDS:
            if (p.id, t) in got or p.views >= t:
                continue
            left = t - p.views
            if best is None or left < best['left']:
                best = {'post_id': p.id, 'views': p.views, 'target': t, 'left': left}
            break
    return best

# user uchun ststistika
def user_summary(user):
    posts = Post.objects.filter(user=user)
    agg = posts.aggregate(
        videos=Count('id', filter=Q(status__in=('published', 'deleted'))),
        views=Sum('views'), likes=Sum('likes'), comments=Sum('comments'),
        reach=Sum('reach'), shares=Sum('shares'), saved=Sum('saved'),
        deleted=Count('id', filter=Q(status='deleted')), last_checked=Max('last_checked_at'))
    ig = instagram_data(user)
    return {
        'cards': {
            'videos': agg['videos'], 'views': agg['views'] or 0, 'likes': agg['likes'] or 0,
            'comments': agg['comments'] or 0, 'followers': ig['followers_count'] if ig else 0,
            'reach': agg['reach'] or 0, 'shares': agg['shares'] or 0, 'saved': agg['saved'] or 0,
            'deleted': agg['deleted'], 'prizes': Prize.objects.filter(user=user).count(),
        },
        'chart': views_growth(posts),
        'next_prize': next_prize(user),
        'last_checked_at': agg['last_checked'],
    }


def prize_data(p):
    return {'id': p.pk, 'user_id': p.user_id, 'username': p.user.username, 'post_id': p.post_id,
            'permalink': p.post.permalink, 'threshold': p.threshold, 'created_at': p.created_at,
            'sent': p.notified_at is not None, 'sent_at': p.notified_at}


def check_upload(f):
    if os.path.splitext(f.name)[1].lower() not in ALLOWED_EXT:
        raise ValidationError({'detail': 'faqat MP4 yoki mov yuklang.'})
    if f.size > settings.MAX_VIDEO_SIZE_MB * 1024 * 1024:
        raise ValidationError({'detail': f'video hajmi {settings.MAX_VIDEO_SIZE_MB} mb dan oshmasin.'})

# faylni saqlash
def save_video(f, owner=None):
    check_upload(f)
    video = Video.objects.create(file=f, owner=owner, status='processing')
    transaction.on_commit(lambda: prepare_video.delay(video.pk))
    return video


def new_link(user, video, days=7, created_by=None):
    return UniqueLink.objects.create(user=user, video=video, token=secrets.token_urlsafe(32),
                                     expires_at=timezone.now() + timedelta(days=days), created_by=created_by)



# aouth

class LoginThrottle(SimpleRateThrottle):
    scope = 'login'

    def get_cache_key(self, request, view):
        name = str(request.data.get('username', '')).lower()
        return self.cache_format % {'scope': self.scope, 'ident': name or self.get_ident(request)}


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        #
        # login_value = attrs.get(self.username_field)
        # password = attrs.get('password')

        user = User.objects.filter(username=attrs.get('username')).first()
        if user and not user.is_active and user.check_password(attrs.get('password')):
            raise PermissionDenied('akkauntingiz faol emas')
        data = super().validate(attrs)
        data['role'] = role(self.user)
        data['username'] = self.user.username
        return data


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    throttle_classes = [LoginThrottle]


class RegisterThrottle(SimpleRateThrottle):
    # bitta ip dan ko'p akkaunt ochib tashlamaslik uchun
    scope = 'register'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


# royxatdan otish
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@throttle_classes([RegisterThrottle])
def register(request):
    name = str(request.data.get('username', '')).strip()
    password = str(request.data.get('password', ''))
    if not re.fullmatch(r'[\w.@+-]{3,150}', name):
        raise ValidationError({'detail': "user kamida 3ta belgi bolishi kerak ."})
    if len(password) < 6:
        raise ValidationError({'detail': "parol kamida 6ta bolsin ."})
    if User.objects.filter(username__iexact=name).exists():
        raise ValidationError({'detail': 'bu username band qaytadan yozing .'})
    with transaction.atomic():
        user = User.objects.create_user(username=name, password=password)
        UserProfile.objects.create(user=user, phone=str(request.data.get('phone', ''))[:20])
    refresh = RefreshToken.for_user(user)
    return Response({'access': str(refresh.access_token), 'refresh': str(refresh),
                     'role': 'user', 'username': user.username}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
def me(request):
    user = request.user
    data = {'id': user.pk, 'username': user.username, 'role': role(user), 'instagram': instagram_data(user),
            'prizes_count': Prize.objects.filter(user=user).count()}
    if data['role'] == 'admin':
        data['mode'] = 'DRY_RUN' if instagram.is_fake() else 'REAL'
    return Response(data)


# unikal link

def _get_link(token):
    link = UniqueLink.objects.select_related('user', 'video').filter(token=token).first()
    if not link or (link.used_at is None and link.expires_at < timezone.now()) or not link.user.is_active:
        raise ValidationError({'detail': LINK_BAD}, code='invalid')
    return link

# video yoylash
@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def link_info(request, token):
    link = _get_link(token)
    post = posts_qs().filter(link=link).first()
    ig = instagram_data(link.user)
    return Response({
        'username': link.user.username,
        'instagram': ig and {k: ig[k] for k in ('username', 'connected', 'profile_picture_url')},
        'video_url': video_url(link.video),
        'expires_at': link.expires_at,
        'caption': link.caption, 'required_words': AiConfig.get().words(),
        'post': post_data(post) if post else None,
    })


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def link_caption(request, token):
    # instagramni ulashdan oldin captinga saqlash kerak
    link = _get_link(token)
    if link.used_at:
        raise ValidationError({'detail': 'video allaqachon joylangan.'})
    # Instagram caption limiti
    link.caption = str(request.data.get('caption', ''))[:2200]
    link.save(update_fields=['caption'])
    return Response({'caption': link.caption})

# instagram ulanish havolasini yaratsih
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def link_connect(request, token):
    link = _get_link(token)
    return Response({'url': oauth_url({'link': link.token})})

# videoni instagramga joylash
@api_view(['POST'])
@permission_classes([permissions.AllowAny])
def link_publish(request, token):
    link = _get_link(token)
    if not InstagramAccount.objects.filter(user=link.user, status='connected').exists():
        raise ValidationError({'detail': 'avval instagramni ulang.'})
    if 'caption' in request.data and not link.used_at:
        link.caption = str(request.data['caption'])[:2200]
        link.save(update_fields=['caption'])
    post = create_post(link)
    return Response(post_data(posts_qs().get(pk=post.pk)))


# user

@api_view(['GET'])
def my_dashboard(request):
    return Response(user_summary(request.user))

# video
@api_view(['GET'])
def my_videos(request):
    qs = posts_qs().filter(user=request.user).order_by('-created_at')
    return paginate(request, qs, post_data)


@api_view(['GET'])
def my_video(request, pk):
    return Response(post_detail(get_object_or_404(posts_qs(), pk=pk, user=request.user)))


def _cooldown_left(user):
    # last = Post.objects.filter(user=user).aggregate(t=Max('created_at'))['t']
    last = Post.objects.filter(user=user, source='site').aggregate(t=Max('created_at'))['t']
    if not last:
        return 0
    # ready = last + timedelta(minutes=settings.POST_COOLDOWN_MINUTES)
    ready = last + timedelta(seconds=settings.POST_COOLDOWN_SECONDS)
    return max(0, int((ready - timezone.now()).total_seconds()))


# tizxmga kirgan foydalanuvchi togridan togri video joylash
@api_view(['GET', 'POST'])
def my_upload(request):
    user = request.user
    if request.method == 'GET':
        cv = common_video()
        return Response({
            'common_video': cv and {'id': cv.pk, 'url': video_url(cv), 'duration': cv.duration},
            'cooldown_seconds': _cooldown_left(user),
            'daily_limit': settings.MAX_POSTS_PER_USER_PER_DAY,
            'today_count': Post.objects.filter(user=user, source='site',
                                               created_at__gte=timezone.now() - timedelta(days=1)).count(),
            'instagram_connected': InstagramAccount.objects.filter(user=user, status='connected').exists(),
            'max_size_mb': settings.MAX_VIDEO_SIZE_MB,
            'required_words': AiConfig.get().words(),
        })

    if not InstagramAccount.objects.filter(user=user, status='connected').exists():
        raise ValidationError({'detail': 'avval Iinstagramni ulang.'})
    # kunlik limit sayt orqali joylash
    today = Post.objects.filter(user=user, source='site', created_at__gte=timezone.now() - timedelta(days=1)).count()
    if today >= settings.MAX_POSTS_PER_USER_PER_DAY:
        return Response({'detail': f'Kunlik limit: 24 soatda {settings.MAX_POSTS_PER_USER_PER_DAY} ta video.',
                         'cooldown_seconds': 0}, status=status.HTTP_400_BAD_REQUEST)
    left = _cooldown_left(user)
    if left:
        return Response({'detail': f'keyingi video {left // 60 + 1} daqiqadan keyin.', 'cooldown_seconds': left},
                        status=status.HTTP_400_BAD_REQUEST)

    if request.FILES.get('file'):
        video = save_video(request.FILES['file'], owner=user)
    else:
        video = common_video()
        if not video:
            raise ValidationError({'detail': "umumiy video hali yuklanmagan. O'z videongizni yuklang."})
    link = new_link(user, video, days=1)
    link.caption = str(request.data.get('caption', ''))[:2200]
    link.save(update_fields=['caption'])
    post = create_post(link)
    return Response(post_data(posts_qs().get(pk=post.pk)), status=status.HTTP_201_CREATED)


# instagramida ozi video joylash
@api_view(['GET', 'POST'])
def my_instagram_media(request):
    account = InstagramAccount.objects.filter(user=request.user, status='connected').first()
    if not account:
        raise ValidationError({'detail': 'avval instagramni ulang.'})

    key = f'ig_reels:{account.pk}'
    reels = cache.get(key) if request.method == 'GET' else None
    if reels is None:
        try:
            reels = instagram.list_reels(account.access_token)
        except instagram.InstagramError as exc:
            raise ValidationError({'detail': f"instagram'dan ro'yxat olinmadi: {exc}"})
        cache.set(key, reels, 60)
    tracked = set(Post.objects.filter(ig_media_id__in=[r['id'] for r in reels]).values_list('ig_media_id', flat=True))

    if request.method == 'GET':
        return Response([{**r, 'tracked': r['id'] in tracked} for r in reels])

    media_id = str(request.data.get('media_id', ''))
    # faqat o'zining videosi
    reel = next((r for r in reels if r['id'] == media_id), None)
    if not reel:
        raise ValidationError({'detail': "Bu video sizning instagramingizda topilmadi."})
    if media_id in tracked:
        raise ValidationError({'detail': "Bu video allaqachon qo'shilgan."})
    published = parse_datetime(reel.get('timestamp') or '') or timezone.now()
    now = timezone.now()
    try:
        with transaction.atomic():
            post = Post.objects.create(
                user=request.user, source='instagram', status='published', ig_media_id=media_id,
                permalink=reel.get('permalink') or '', caption=reel.get('caption') or '',
                published_at=published, next_check_at=now)
    except IntegrityError:
        raise ValidationError({'detail': "Bu video allaqachon qo'shilgan."})
    transaction.on_commit(lambda: queue_analysis(post.pk))
    return Response(post_data(posts_qs().get(pk=post.pk)), status=status.HTTP_201_CREATED)


@api_view(['GET'])
def my_prizes(request):
    prizes = list(Prize.objects.filter(user=request.user).select_related('user', 'post').order_by('-created_at'))
    steps = []
    for t in THRESHOLDS:
        first = min((p for p in prizes if p.threshold == t), key=lambda p: p.created_at, default=None)
        steps.append({'threshold': t, 'achieved': first is not None, 'prize': first and prize_data(first)})
    return Response({'steps': steps, 'items': [prize_data(p) for p in prizes], 'next': next_prize(request.user)})


@api_view(['POST'])
def change_password(request):
    user = request.user
    old, new = request.data.get('old_password', ''), request.data.get('new_password', '')
    if not user.check_password(old):
        raise ValidationError({'detail': "eski parol noto'g'ri."})
    if len(new) < 6:
        raise ValidationError({'detail': "Yangi parol kamida 6 belgi bo'lsin."})
    user.set_password(new)
    user.save(update_fields=['password'])
    return Response({'ok': True})


@api_view(['POST'])
def instagram_connect(request):
    return Response({'url': oauth_url({'u': request.user.pk})})


@api_view(['POST'])
def instagram_disconnect(request):
    InstagramAccount.objects.filter(user=request.user).delete()
    return Response({'ok': True})


# ---------- admin ----------

def _daily_posts(days=30):
    start = timezone.localdate() - timedelta(days=days - 1)
    counts = dict(Post.objects.filter(published_at__date__gte=start).annotate(d=TruncDate('published_at'))
                  .values('d').annotate(c=Count('id')).values_list('d', 'c'))
    return [{'date': (start + timedelta(days=i)).isoformat(), 'posts': counts.get(start + timedelta(days=i), 0)}
            for i in range(days)]


@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_dashboard(request):
    now = timezone.now()
    users = User.objects.filter(is_staff=False)
    posts = Post.objects.all()
    agg = posts.aggregate(
        total=Count('id', filter=Q(status__in=('published', 'deleted'))),
        today=Count('id', filter=Q(published_at__date=timezone.localdate())),
        deleted=Count('id', filter=Q(status='deleted')),
        views=Sum('views'), reach=Sum('reach'))

    def period(delta):
        since = now - delta
        return {'logins': users.filter(last_login__gte=since).count(),
                'posts': posts.filter(created_at__gte=since).count(),
                'checks': posts.filter(last_checked_at__gte=since).count()}

    top = (users.annotate(views=Sum('posts__views'), videos=Count('posts'))
           .filter(views__gt=0).order_by('-views').values('id', 'username', 'views', 'videos')[:10])
    return Response({
        'cards': {
            'users': users.count(),
            'active_users': users.filter(is_active=True, instagram__status='connected').count(),
            'videos': agg['total'], 'today': agg['today'], 'deleted': agg['deleted'],
            'views': agg['views'] or 0, 'reach': agg['reach'] or 0,
            'prizes': Prize.objects.count(), 'prizes_sent': Prize.objects.exclude(notified_at=None).count(),
        },
        'last_hour': period(timedelta(hours=1)), 'last_day': period(timedelta(days=1)),
        'daily_posts': _daily_posts(), 'views_growth': views_growth(posts), 'top_users': list(top),
    })


def admin_user_row(u):
    acc = getattr(u, 'instagram', None)
    return {
        'id': u.pk, 'username': u.username, 'is_active': u.is_active, 'role': role(u),
        'instagram': acc and {'username': acc.username, 'status': acc.status},
        'followers': acc.followers_count if acc else 0,
        'videos': u.videos_count, 'views': u.views_sum or 0, 'date_joined': u.date_joined,
    }


@api_view(['GET', 'POST'])
@permission_classes([IsAdmin])
def admin_users(request):
    if request.method == 'POST':
        name = str(request.data.get('username', '')).strip()
        password = str(request.data.get('password', ''))
        if not name or len(password) < 6:
            raise ValidationError({'detail': "Username va kamida 6 belgili parol kiriting."})
        if User.objects.filter(username=name).exists():
            raise ValidationError({'detail': 'Bu username band.'})
        video = common_video()
        with transaction.atomic():
            user = User.objects.create_user(username=name, password=password)
            UserProfile.objects.create(user=user, phone=str(request.data.get('phone', ''))[:20])
            link = new_link(user, video, created_by=request.user) if video else None
        return Response({
            'id': user.pk, 'username': user.username, 'link': link and link_data(link),
            'warning': None if link else "umumiy videp yuq avval videolar yuklang .",
        }, status=status.HTTP_201_CREATED)

    qs = (User.objects.filter(is_staff=False).select_related('instagram')
          .annotate(videos_count=Count('posts', distinct=True), views_sum=Sum('posts__views'))
          .order_by('-date_joined'))
    q = request.query_params.get('q', '').strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(instagram__username__icontains=q))
    f = request.query_params.get('filter')
    if f == 'active':
        qs = qs.filter(is_active=True)
    elif f == 'blocked':
        qs = qs.filter(is_active=False)
    elif f == 'no_instagram':
        qs = qs.filter(Q(instagram__isnull=True) | ~Q(instagram__status='connected'))
    return paginate(request, qs, admin_user_row)


@api_view(['GET', 'DELETE'])
@permission_classes([IsAdmin])
def admin_user(request, pk):
    user = get_object_or_404(User, pk=pk)
    if request.method == 'DELETE':
        if user == request.user or role(user) == 'admin':
            raise ValidationError({'detail': "adminni ochirib bolmaydi."})
        user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    links = UniqueLink.objects.filter(user=user, used_at=None, expires_at__gt=timezone.now()).order_by('-created_at')
    posts = posts_qs().filter(user=user).order_by('-created_at')[:100]
    return Response({
        'id': user.pk, 'username': user.username, 'is_active': user.is_active, 'role': role(user),
        'date_joined': user.date_joined, 'last_login': user.last_login,
        'instagram': instagram_data(user), **user_summary(user),
        'videos': [post_data(p) for p in posts],
        'prizes': [prize_data(p) for p in Prize.objects.filter(user=user).select_related('user', 'post')],
        'links': [link_data(l) for l in links],
    })


@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_user_link(request, pk):
    user = get_object_or_404(User, pk=pk)
    video = common_video()
    if not video:
        raise ValidationError({'detail': "umumiy video yuq avval videolar bolimidan video yuklang ."})
    UniqueLink.objects.filter(user=user, used_at=None, expires_at__gt=timezone.now()).update(expires_at=timezone.now())
    days = int(request.data.get('days') or 7)
    return Response(link_data(new_link(user, video, days=max(1, days), created_by=request.user)))


@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_user_block(request, pk):
    user = get_object_or_404(User, pk=pk)
    if role(user) == 'admin':
        raise ValidationError({'detail': "adminni bloklab bo'lmaydi."})
    user.is_active = not bool(request.data.get('blocked'))
    user.save(update_fields=['is_active'])
    return Response({'is_active': user.is_active})


@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_videos(request):
    qs = posts_qs().order_by('-created_at')
    p = request.query_params
    if p.get('status'):
        qs = qs.filter(status=p['status'])
    ai_filter = p.get('ai')
    not_passed = Q(ai_override=False) | Q(ai_override__isnull=True, ai_passed=False)
    if ai_filter == 'failed':
        qs = qs.filter(not_passed)
    elif ai_filter == 'passed':
        qs = qs.filter(Q(ai_override=True) | Q(ai_override__isnull=True, ai_passed=True))
    elif ai_filter == 'unchecked':     #
        qs = qs.filter(ai_override__isnull=True, ai_passed__isnull=True)
    elif ai_filter == 'edited':
        qs = qs.filter(ai_override__isnull=False)
    if p.get('source'):
        qs = qs.filter(source=p['source'])
    if p.get('date_from'):
        qs = qs.filter(created_at__date__gte=p['date_from'])
    if p.get('date_to'):
        qs = qs.filter(created_at__date__lte=p['date_to'])
    if p.get('q'):
        qs = qs.filter(Q(user__username__icontains=p['q']) | Q(user__instagram__username__icontains=p['q']))
    return paginate(request, qs, post_data)


@api_view(['GET', 'POST'])
@permission_classes([IsAdmin])
def admin_common_video(request):
    if request.method == 'POST':
        f = request.FILES.get('file')
        if not f:
            raise ValidationError({'detail': 'Video faylni tanlang.'})
        save_video(f)
    cv = common_video()
    latest = Video.objects.filter(owner=None).exclude(transcript='loadtest').order_by('-created_at').first()
    return Response({
        'video': cv and {'id': cv.pk, 'url': video_url(cv), 'duration': cv.duration,
                         'created_at': cv.created_at, 'has_transcript': bool(cv.transcript),
                         'posts': cv.post_set.count()},
        'upload': latest and latest.status != 'ready' and {'id': latest.pk, 'status': latest.status, 'error': latest.error},
    })


@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_prizes(request):
    qs = Prize.objects.select_related('user', 'post').order_by('notified_at', '-created_at')
    sent = request.query_params.get('sent')
    if sent == '0':
        qs = qs.filter(notified_at=None)
    elif sent == '1':
        qs = qs.exclude(notified_at=None)
    return paginate(request, qs, prize_data)


@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_prize_sent(request, pk):
    prize = get_object_or_404(Prize, pk=pk)
    prize.notified_at = None if request.data.get('sent') is False else timezone.now()
    prize.save(update_fields=['notified_at'])
    return Response(prize_data(Prize.objects.select_related('user', 'post').get(pk=pk)))

# tizim holati va manitoring
@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_system(request):
    from config.celery import app as celery_app

    queues, broker_ok = {}, True
    try:
        r = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_timeout=2)
        for q in ('publish', 'checks', 'ai'):
            queues[q] = r.llen(q)
    except redis.RedisError:
        broker_ok = False
    workers = cache.get('celery_workers')
    if workers is None:
        try:
            workers = sorted(name for reply in celery_app.control.ping(timeout=1.0) for name in reply)
        except Exception:
            workers = []
        cache.set('celery_workers', workers, 60)

    now = timezone.now()
    usage = cache.get('ig_api_usage')
    errors = (posts_qs().exclude(last_error='').order_by('-updated_at')[:20])
    return Response({
        'mode': 'DRY_RUN' if instagram.is_fake() else 'REAL',
        'broker_ok': broker_ok, 'queues': queues, 'workers': workers,
        'last_check_at': Post.objects.aggregate(t=Max('last_checked_at'))['t'],
        'last_schedule_at': cache.get('last_schedule_due_checks'),
        'api_usage_percent': usage['percent'] if usage else None,
        'posts_waiting': Post.objects.filter(status__in=('pending', 'processing')).count(),
        'posts_stuck': Post.objects.filter(status__in=('pending', 'processing'),
                                           updated_at__lt=now - timedelta(minutes=30)).count(),
        'tokens_expiring': InstagramAccount.objects.filter(status='connected',
                                                           token_expires_at__lt=now + timedelta(days=7)).count(),
        'needs_reauth': InstagramAccount.objects.filter(status='needs_reauth').count(),
        'errors': [{'post_id': p.pk, 'username': p.user.username, 'status': p.status,
                    'error': p.last_error, 'at': p.updated_at} for p in errors],
    })

# tokeni eskirgan userga qayta yuborish
@api_view(['GET'])
@permission_classes([IsAdmin])
def admin_user_reconnect(request, pk):
    signed = signing.dumps({'u': pk}, salt='ig-reconnect')
    return Response({'url': f'{settings.PUBLIC_BASE_URL}/instagram/reconnect/{signed}/'})


# ---------- admin: AI tekshiruv ----------

def topic_data(t):
    return {'id': t.id, 'name': t.name, 'description': t.description, 'min_percent': t.min_percent,
            'is_active': t.is_active, 'order': t.order}


def _topic_fields(data):
    name = str(data.get('name', '')).strip()
    if not name:
        raise ValidationError({'detail': 'Mavzu nomini yozing.'})
    try:
        pct = int(data.get('min_percent', 60))
    except (TypeError, ValueError):
        raise ValidationError({'detail': "Minimal foiz son bo'lsin."})
    return {'name': name[:200], 'description': str(data.get('description', '')),
            'min_percent': max(0, min(100, pct)), 'is_active': bool(data.get('is_active', True)),
            'order': int(data.get('order') or 0)}


@api_view(['GET', 'PUT'])
@permission_classes([IsAdmin])
def admin_ai(request):
    config = AiConfig.get()
    if request.method == 'PUT':
        d = request.data
        config.enabled = bool(d.get('enabled', config.enabled))
        config.required_words = str(d.get('required_words', config.required_words))
        config.instructions = str(d.get('instructions', config.instructions))
        config.save()
    posts = Post.objects.filter(status__in=('published', 'deleted'))
    return Response({
        'config': {'enabled': config.enabled, 'required_words': config.required_words,
                   'instructions': config.instructions, 'words': config.words()},
        'topics': [topic_data(t) for t in Topic.objects.all()],
        'model': settings.CLAUDE_MODEL, 'whisper': 'OpenAI API' if settings.OPENAI_API_KEY else f'lokal ({settings.WHISPER_MODEL})',
        'api_key_set': bool(settings.ANTHROPIC_API_KEY),
        'api_key_valid': settings.ANTHROPIC_API_KEY.startswith('sk-ant-'),
        'stats': posts.aggregate(
            checked=Count('id', filter=Q(ai_status='done')),
            passed=Count('id', filter=Q(ai_override=True) | Q(ai_override__isnull=True, ai_passed=True)),
            failed=Count('id', filter=Q(ai_override=False) | Q(ai_override__isnull=True, ai_passed=False)),
            waiting=Count('id', filter=Q(ai_status__in=('pending', 'running'))),
            errors=Count('id', filter=Q(ai_status='failed')),
            edited=Count('id', filter=Q(ai_override__isnull=False))),
    })


@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_topics(request):
    return Response(topic_data(Topic.objects.create(**_topic_fields(request.data))), status=status.HTTP_201_CREATED)


@api_view(['PUT', 'DELETE'])
@permission_classes([IsAdmin])
def admin_topic(request, pk):
    topic = get_object_or_404(Topic, pk=pk)
    if request.method == 'DELETE':
        topic.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    for k, v in _topic_fields(request.data).items():
        setattr(topic, k, v)
    topic.save()
    return Response(topic_data(topic))


@api_view(['GET', 'PUT'])
@permission_classes([IsAdmin])
def admin_video(request, pk):
    post = get_object_or_404(posts_qs(), pk=pk)
    if request.method == 'PUT':
        d = request.data
        result = dict(post.ai_result or {})
        edits = {int(t['topic_id']): t for t in d.get('topics', []) if 'topic_id' in t}
        if edits:
            current = {t['topic_id']: t for t in result.get('topics', [])}
            for topic in Topic.objects.filter(pk__in=edits):
                row = current.get(topic.id) or {'topic_id': topic.id, 'name': topic.name, 'reason': 'admin baholadi'}
                new_pct = max(0, min(100, int(edits[topic.id].get('percent', row.get('percent', 0)))))
                if row.get('percent') != new_pct:
                    row['edited'] = True
                    row.setdefault('ai_percent', row.get('percent'))
                row['percent'] = new_pct
                row['min_percent'] = topic.min_percent
                current[topic.id] = row
            result['topics'] = list(current.values())
            score, passed = ai.decide(result, post.caption, AiConfig.get().words())
            post.ai_result, post.ai_score, post.ai_passed, post.ai_error = result, score, passed, ''
            if post.ai_status != 'done':
                post.ai_status, post.ai_checked_at = 'done', timezone.now()
        if 'override' in d:
            post.ai_override = d['override'] if d['override'] in (True, False) else None
        post.save()
        if post.passed:
            award_prizes(post)
        post = posts_qs().get(pk=pk)
    return Response(post_detail(post))


@api_view(['POST'])
@permission_classes([IsAdmin])
def admin_video_reanalyze(request, pk):
    post = get_object_or_404(Post, pk=pk)
    if post.status not in ('published', 'deleted'):
        raise ValidationError({'detail': 'Video hali joylanmagan.'})
    queue_analysis(post.pk)
    return Response(post_detail(posts_qs().get(pk=pk)))
