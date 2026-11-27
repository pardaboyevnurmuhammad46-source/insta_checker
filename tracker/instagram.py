import json
import logging
import random
import urllib.parse
import time
import uuid
import zlib

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

GRAPH = 'https://graph.instagram.com/v21.0'
SCOPES = 'instagram_business_basic,instagram_business_content_publish,instagram_business_manage_insights'

last_usage = 0


class InstagramError(Exception):

    def __init__(self, message, kind='other'):
        super().__init__(message)
        self.kind = kind


def is_fake() -> bool:
    return settings.INSTAGRAM_MODE in ('fake', 'mock')

# fake rejim uchun
def _count(name: str, token: str = '') -> None:

    try:
        for key in (f'igcalls:{name}', f'igcalls_tok:{token}' if token else None):
            if key and not cache.add(key, 1, 7 * 24 * 3600):
                cache.incr(key)
    except Exception:
        pass


def _read_usage(resp):
    global last_usage
    percents = []
    for name in ('X-App-Usage', 'X-Business-Use-Case-Usage'):
        raw = resp.headers.get(name)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        items = [i for v in data.values() if isinstance(v, list) for i in v] if name != 'X-App-Usage' else [data]
        for item in items:
            for key in ('call_count', 'total_cputime', 'total_time'):
                if isinstance(item.get(key), (int, float)):
                    percents.append(item[key])
    last_usage = max(percents) if percents else 0
    cache.set('ig_api_usage', {'percent': last_usage, 'at': time.time()}, 24 * 3600)
    if last_usage > 80:
        logger.warning('Instagram limiti %s%% ga yetdi', last_usage)


def _check(resp: requests.Response) -> dict:
    _read_usage(resp)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code == 200 and 'error' not in data:
        return data

    err = data.get('error') or {}
    code, sub = err.get('code'), err.get('error_subcode')
    msg = err.get('message') or resp.text[:300]
    if code in (190, 102, 463, 467):
        kind = 'token'
    elif code in (4, 17, 32, 613, 9) or resp.status_code == 429:
        kind = 'rate'
    elif (code == 100 and sub == 33) or resp.status_code == 404:
        kind = 'gone'
    else:
        kind = 'other'
    raise InstagramError(f'Instagram xatosi: {msg}', kind)


def _get(url, **params):
    try:
        return _check(requests.get(url, params=params, timeout=20))
    except requests.RequestException as exc:
        raise InstagramError(f'Tarmoq xatosi: {exc}') from exc


def _post(url, **data):
    try:
        return _check(requests.post(url, data=data, timeout=30))
    except requests.RequestException as exc:
        raise InstagramError(f'Tarmoq xatosi: {exc}') from exc


# ---------- OAuth ----------

def auth_url(state: str) -> str:
    params = {
        'client_id': settings.INSTAGRAM_APP_ID,
        'redirect_uri': settings.INSTAGRAM_REDIRECT_URI,
        'response_type': 'code',
        'scope': SCOPES,
        'state': state,
    }
    return 'https://www.instagram.com/oauth/authorize?' + urllib.parse.urlencode(params)

# token
def exchange_code(code: str) -> dict:
    if is_fake():
        _count('exchange_code')
        uid = str(random.randint(10 ** 9, 10 ** 10))
        return {'access_token': f'fake_{uid}', 'user_id': uid, 'expires_in': 5184000}
    short = _post(
        'https://api.instagram.com/oauth/access_token',
        client_id=settings.INSTAGRAM_APP_ID,
        client_secret=settings.INSTAGRAM_APP_SECRET,
        grant_type='authorization_code',
        redirect_uri=settings.INSTAGRAM_REDIRECT_URI,
        code=code.split('#_')[0],
    )
    long = _get(
        'https://graph.instagram.com/access_token',
        grant_type='ig_exchange_token',
        client_secret=settings.INSTAGRAM_APP_SECRET,
        access_token=short['access_token'],
    )
    return {
        'access_token': long['access_token'],
        'user_id': str(short.get('user_id', '')),
        'expires_in': int(long.get('expires_in', 5184000)),
    }


def refresh_token(token: str) -> dict:
    if is_fake():
        _count('refresh_token', token)
        return {'access_token': token, 'expires_in': 5184000}
    return _get('https://graph.instagram.com/refresh_access_token', grant_type='ig_refresh_token', access_token=token)


def fake_followers(uid: str) -> int:
    return 100 + zlib.crc32(uid.encode()) % 5000


def fake_stats(views: int) -> dict:

    return {'views': views, 'likes': views // 10, 'comments': views // 50, 'reach': views * 7 // 10,
            'shares': views // 100, 'saved': views // 200}


INSIGHTS = ('views', 'reach', 'shares', 'saved')


def get_profile(token: str) -> dict:
    if is_fake():
        _count('get_profile', token)
        uid = token.split('_')[-1]
        # followers_count=random.randint(100, 5000)
        return {'user_id': uid, 'username': 'demo_' + uid[-5:], 'profile_picture_url': '',
                'account_type': 'BUSINESS', 'followers_count': fake_followers(uid)}
    data = _get(f'{GRAPH}/me', fields='user_id,username,account_type,followers_count,profile_picture_url',
                access_token=token)
    return {
        'user_id': str(data.get('user_id') or data.get('id') or ''),
        'username': data.get('username', ''),
        'account_type': (data.get('account_type') or '').upper(),
        'followers_count': int(data.get('followers_count') or 0),
        'profile_picture_url': data.get('profile_picture_url') or '',
    }


# rels joylash

# limint
def publishing_quota_left(ig_user_id: str, token: str) -> int:
    if is_fake():
        _count('publishing_quota_left', token)
        return 50
    data = _get(f'{GRAPH}/{ig_user_id}/content_publishing_limit', fields='config,quota_usage', access_token=token)
    item = (data.get('data') or [{}])[0]
    total = (item.get('config') or {}).get('quota_total', 50)
    return total - int(item.get('quota_usage') or 0)

# koneynr yaratish instagramga ulasb olish

def create_container(ig_user_id: str, token: str, video_url: str, caption: str) -> str:
    if is_fake():
        _count('create_container', token)
        return f'fake_c_{uuid.uuid4().hex[:12]}'
    data = _post(f'{GRAPH}/{ig_user_id}/media', media_type='REELS', video_url=video_url,
                 caption=caption, share_to_feed='true', access_token=token)
    return str(data['id'])

# 2-bos ststus yaratish

def container_status(container_id: str, token: str) -> tuple[str, str]:
    if is_fake():
        _count('container_status', token)
        return random.choice(['IN_PROGRESS', 'FINISHED', 'FINISHED']), ''
    data = _get(f'{GRAPH}/{container_id}', fields='status_code,status', access_token=token)
    return data.get('status_code', ''), data.get('status', '')

# 3- bos nashr qilish

def publish_container(ig_user_id: str, token: str, container_id: str) -> str:
    if is_fake():
        _count('publish_container', token)
        return f'fake_m_{uuid.uuid4().hex[:12]}'
    return str(_post(f'{GRAPH}/{ig_user_id}/media_publish', creation_id=container_id, access_token=token)['id'])


def get_media(media_id: str, token: str, fields: str) -> dict:
    if is_fake():
        _count('get_media', token)
        return {'id': media_id, 'permalink': f'https://www.instagram.com/reel/{media_id}/',
                'timestamp': '', 'media_url': '', 'like_count': 0, 'comments_count': 0}
    return _get(f'{GRAPH}/{media_id}', fields=fields, access_token=token)

# instagram songgi qoygan videoni saytga tanash
def list_reels(token: str, limit: int = 30) -> list[dict]:
    if is_fake():
        _count('list_reels', token)
        base = int(token.split('_')[-1][-6:] or 1) if token.split('_')[-1].isdigit() else 1
        return [{'id': f'fake_ig_{base}_{i}', 'caption': f'Sinov video #{i} #aksiya',
                 'permalink': f'https://www.instagram.com/reel/fake{base}{i}/', 'thumbnail_url': '',
                 'timestamp': '2026-11-25T10:00:00+0000', 'media_type': 'VIDEO'} for i in range(1, 4)]
    data = _get(f'{GRAPH}/me/media', access_token=token, limit=limit,
                fields='id,caption,media_type,media_product_type,permalink,thumbnail_url,timestamp')
    return [m for m in data.get('data', []) if m.get('media_type') == 'VIDEO']


# ---------- Statistika ----------

def _insight_value(item: dict) -> int:
    values = item.get('values') or []
    val = values[0].get('value') if values else (item.get('total_value') or {}).get('value')
    return int(val or 0)


def get_views(media_id: str, token: str) -> int:
    if is_fake():
        _count('get_views', token)
        return random.randint(0, 6000)
    ins = _get(f'{GRAPH}/{media_id}/insights', metric='views', access_token=token)
    for item in ins.get('data', []):
        return _insight_value(item)
    return 0

# bitta post
def get_insights(media_id: str, token: str) -> dict:
    if is_fake():
        _count('get_insights', token)
        return {k: v for k, v in fake_stats(random.randint(0, 6000)).items() if k in INSIGHTS}
    try:
        ins = _get(f'{GRAPH}/{media_id}/insights', metric=','.join(INSIGHTS), access_token=token)
    except InstagramError as exc:
        if exc.kind != 'other':
            raise
        return {'views': get_views(media_id, token)}
    natija = {}
    for item in ins.get('data', []):
        if item.get('name') in INSIGHTS:
            natija[item['name']] = _insight_value(item)
    return natija


def list_media(token: str, current: dict) -> dict:
    """
    Userning postlarini /me/media orqali sahifalab oladi.
    current = {media_id: hozirgi_views}. Qaytaradi: {media_id: {likes, comments, views, reach, shares, saved}}.
    views None bo'lsa — field expansion ishlamagan, alohida so'rash kerak.
    """
    if is_fake():
        _count('list_media', token)
        # like/komment ESKI ko'rishdan hisoblanardi (yangi ko'rish bilan mos kelmasdi)
        natija = {}
        for media_id, views in current.items():
            natija[media_id] = fake_stats(views + random.randint(1, 800))
        return natija

    # fields = 'id,like_count,comments_count,insights.metric(views)'
    # reach (nechta alohida odam ko'rdi), ulashish, saqlash — o'sha bitta so'rovda
    try:
        page = _get(f'{GRAPH}/me/media', limit=100, access_token=token,
                    fields='id,like_count,comments_count,insights.metric(views,reach,shares,saved)')
    except InstagramError as exc:
        if exc.kind != 'other':
            raise
        try:
            page = _get(f'{GRAPH}/me/media', limit=100, access_token=token,
                        fields='id,like_count,comments_count,insights.metric(views)')
        except InstagramError as exc2:
            if exc2.kind != 'other':
                raise
            page = _get(f'{GRAPH}/me/media', limit=100, access_token=token, fields='id,like_count,comments_count')

    result = {}
    while True:
        for m in page.get('data', []):
            post = {
                'likes': int(m.get('like_count') or 0),
                'comments': int(m.get('comments_count') or 0),
                'views': None,
            }
            insights = m.get('insights') or {}
            for item in insights.get('data', []):
                nom = item.get('name') or 'views'
                post[nom] = _insight_value(item)
            result[str(m['id'])] = post
        nxt = (page.get('paging') or {}).get('next')
        if not nxt or all(mid in result for mid in current):
            break
        try:
            page = _check(requests.get(nxt, timeout=20))
        except requests.RequestException as exc:
            raise InstagramError(f'Tarmoq xatosi: {exc}') from exc
    return result

# aniq tekshirish 1ta post
def get_media_stats(media_id: str, token: str) -> dict:
    if is_fake():
        _count('get_media_stats', token)
        return {'likes': 0, 'comments': 0, 'views': None}
    m = _get(f'{GRAPH}/{media_id}', fields='id,like_count,comments_count', access_token=token)
    return {'likes': int(m.get('like_count') or 0), 'comments': int(m.get('comments_count') or 0), 'views': None}
