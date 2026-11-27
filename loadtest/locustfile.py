"""
Insta Checker yuk testi. To'g'ridan-to'g'ri emas, ./loadtest.sh orqali ishga tushiring.

Foydalanuvchi turlari:
- PanelUser (aralash, sigim): panel, joylash, video yuklash + yuk ostida ikki tekshiruv:
    XAVFSIZLIK: begona userning posti / videosi / statistika tarixi ochilmasligi, /api/me/posts da
                faqat o'z postlari bo'lishi kerak;
    STATISTIKA: /api/me/summary dagi posts_count va total_views /api/me/posts yig'indisiga teng.
- AdminUser: admin panel (har 20 oddiy userga 1 ta).
- VideoUser (LT_VIDEO_ONLY=1 da faqat shu ishlaydi, ./loadtest.sh tanlaydi): video quvuri bosqichlari:
    yuklash -> 9:16 konvertatsiya -> Instagram'da chiqdi -> AI natijasi -> birinchi statistika.

Tekshiruv va bosqich natijalari Locust jadvaliga alohida tur sifatida yoziladi (XAVFSIZLIK,
STATISTIKA, BOSQICH). Test oxirida Locust ko'rgan raqamlar $LT_OUT/locust_counts.json ga yoziladi
(./loadtest.sh verify ularni baza bilan solishtiradi).
"""
import itertools
import json
import os
import random
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from locust import HttpUser, between, events, task
from locust.exception import StopUser

ACCOUNTS = int(os.getenv('LT_ACCOUNTS', '1000'))
PASSWORD = os.getenv('LT_PASSWORD', 'loadtest123')
ADMIN = (os.getenv('LT_ADMIN', 'admin'), os.getenv('LT_ADMIN_PASSWORD', 'admin123'))
VIDEO_FILE = Path(__file__).parent / '.cache' / 'video_16x9.mp4'
VIDEO_BYTES = VIDEO_FILE.read_bytes() if VIDEO_FILE.exists() else b''
STAGE_TIMEOUT = int(os.getenv('LT_STAGE_TIMEOUT', '600'))

_accounts = itertools.count(0)
_lock = threading.Lock()
# Butun test bo'yicha: kim qaysi post / videoga ega (begona obyektni so'rash uchun)
POSTS_BY_OWNER: dict[str, set[int]] = defaultdict(set)
VIDEOS_BY_OWNER: dict[str, set[int]] = defaultdict(set)
COUNTS = {'publish_202': 0, 'publish_409': 0, 'publish_429': 0, 'upload_201': 0, 'logins': 0}
PUBLISHED_SEEN: dict[str, set[int]] = defaultdict(set)   # Locust 'published' deb ko'rgan postlar
LAST_SUMMARY: dict[str, dict] = {}
STARTED_AT = datetime.now(timezone.utc).isoformat()


def check(env, kind: str, name: str, ok: bool, detail: str = '', ms: float = 0.0):
    """Tekshiruv natijasini Locust jadvaliga yozadi: muvaffaqiyat ham sanaladi (nechta tekshirilgani ko'rinsin)."""
    env.events.request.fire(request_type=kind, name=name, response_time=ms, response_length=0,
                            exception=None if ok else AssertionError(detail[:200]), context={})


def items(resp_json):
    return resp_json.get('results', []) if isinstance(resp_json, dict) else resp_json


class BaseUser(HttpUser):
    abstract = True

    def login(self, username: str, password: str):
        with self.client.post('/api/token/', json={'username': username, 'password': password},
                              name='/api/token/', catch_response=True) as r:
            if r.status_code != 200:
                r.failure(f"login {username}: {r.status_code}")
                raise StopUser()
            self.client.headers['Authorization'] = f"Bearer {r.json()['access']}"
        with _lock:
            COUNTS['logins'] += 1


class PanelUser(BaseUser):
    weight = 20
    wait_time = between(2, 5)

    def on_start(self):
        self.username = f"lt{next(_accounts) % ACCOUNTS + 1}"
        self.login(self.username, PASSWORD)

    # --- Oddiy panel ---
    @task(10)
    def summary(self):
        r = self.client.get('/api/me/summary/')
        if r.ok:
            LAST_SUMMARY[self.username] = r.json()

    @task(5)
    def posts(self):
        r = self.client.get('/api/me/posts/?page_size=100', name='/api/me/posts/')
        if r.ok:
            self._check_own_posts(items(r.json()))

    @task(3)
    def notifications(self):
        self.client.get('/api/me/notifications/')

    @task(2)
    def prizes(self):
        self.client.get('/api/me/prizes/')

    @task(3)
    def publish_status(self):
        r = self.client.get('/api/user/publish-status/')
        if r.ok and r.json().get('status') == 'published' and r.json().get('post_id'):
            with _lock:
                PUBLISHED_SEEN[self.username].add(r.json()['post_id'])

    @task(1)
    def publish(self):
        with self.client.post('/api/user/publish/', name='/api/user/publish/', catch_response=True) as r:
            if r.status_code == 202:
                r.success()
                with _lock:
                    COUNTS['publish_202'] += 1
                    if r.json().get('post_id'):
                        POSTS_BY_OWNER[self.username].add(r.json()['post_id'])
            elif r.status_code in (409, 429):  # jarayonda post bor / kunlik limit: biznes qoidasi
                r.success()
                with _lock:
                    COUNTS[f'publish_{r.status_code}'] += 1
            elif r.status_code == 400 and 'tayyorlanmoqda' in r.text:
                r.success()  # yangi yuklangan video hali 9:16 ga o'tkazilmoqda: biznes javobi
                with _lock:
                    COUNTS['publish_400_video_processing'] = COUNTS.get('publish_400_video_processing', 0) + 1
            else:
                r.failure(f"{r.status_code} {r.text[:120]}")

    @task(1)
    def upload_video(self):
        if not VIDEO_BYTES:
            return
        r = self.client.post('/api/user/upload-video/', files={'file': ('lt.mp4', VIDEO_BYTES, 'video/mp4')},
                             data={'title': f'{self.username} video'}, name='/api/user/upload-video/')
        if r.status_code == 201:
            with _lock:
                COUNTS['upload_201'] += 1
                VIDEOS_BY_OWNER[self.username].add(r.json()['id'])

    # --- Yuk ostidagi tekshiruvlar ---
    def _check_own_posts(self, posts: list[dict]):
        mine = all(p.get('user_name') == self.username for p in posts)
        check(self.environment, 'XAVFSIZLIK', "me/posts da faqat o'z postlari", mine,
              f"{self.username} ro'yxatida begona: {[p.get('user_name') for p in posts if p.get('user_name') != self.username][:3]}")
        with _lock:
            POSTS_BY_OWNER[self.username].update(p['id'] for p in posts)

    def _foreign(self, registry: dict[str, set[int]]):
        with _lock:
            others = [(u, ids) for u, ids in registry.items() if u != self.username and ids]
            if not others:
                return None, None
            owner, ids = random.choice(others)
            return owner, random.choice(list(ids))

    @task(2)
    def security_checks(self):
        owner, pid = self._foreign(POSTS_BY_OWNER)
        if pid:
            for path, label in ((f'/api/me/posts/{pid}/history/', "begona post tarixi"),
                                (f'/api/posts/{pid}/', "begona post (DRF)")):
                with self.client.get(path, name=f'[xavfsizlik] {label}', catch_response=True) as r:
                    r.success()  # 404 kutilgan javob, HTTP xato emas
                    check(self.environment, 'XAVFSIZLIK', f"{label} ochilmasligi kerak", r.status_code in (403, 404),
                          f"{self.username} {owner} ning #{pid} postini ochdi: {r.status_code}")
        owner, vid = self._foreign(VIDEOS_BY_OWNER)
        if vid:
            with self.client.get(f'/api/videos/{vid}/', name='[xavfsizlik] begona video', catch_response=True) as r:
                r.success()
                check(self.environment, 'XAVFSIZLIK', "begona shaxsiy video ochilmasligi kerak", r.status_code in (403, 404),
                      f"{self.username} {owner} ning #{vid} videosini ochdi: {r.status_code}")

    @task(2)
    def statistics_check(self):
        s1 = self.client.get('/api/me/summary/', name='[statistika] /api/me/summary/')
        r = self.client.get('/api/me/posts/?page_size=100', name='[statistika] /api/me/posts/')
        s2 = self.client.get('/api/me/summary/', name='[statistika] /api/me/summary/')
        if not (s1.ok and r.ok and s2.ok):
            return
        a, b = s1.json(), s2.json()
        if (a['posts_count'], a['total_views']) != (b['posts_count'], b['total_views']) or r.json().get('next'):
            return  # orada fon tekshiruvi qiymatni o'zgartirdi yoki 100 dan ortiq post: solishtirib bo'lmaydi
        posts = items(r.json())
        self._check_own_posts(posts)
        views = sum(p['views'] for p in posts)
        check(self.environment, 'STATISTIKA', "summary posts_count = postlar soni", a['posts_count'] == len(posts),
              f"{self.username}: summary {a['posts_count']} != postlar {len(posts)}")
        check(self.environment, 'STATISTIKA', "summary total_views = views yig'indisi", a['total_views'] == views,
              f"{self.username}: summary {a['total_views']} != yig'indi {views}")


class AdminUser(BaseUser):
    weight = 1
    wait_time = between(3, 8)

    def on_start(self):
        self.login(*ADMIN)

    @task(3)
    def summary(self):
        self.client.get('/api/admin/summary/')

    @task(1)
    def users_list(self):
        self.client.get('/api/admin/users/?page=1', name='/api/admin/users/')

    @task(1)
    def posts_list(self):
        self.client.get('/api/admin/posts/?page=1', name='/api/admin/posts/')


class VideoUser(BaseUser):
    """Video quvuri: har bosqich alohida BOSQICH qatori (soniyalarda, jadvalda ms)."""
    weight = 1
    wait_time = between(5, 10)

    def on_start(self):
        self.username = f"lt{next(_accounts) % ACCOUNTS + 1}"
        self.login(self.username, PASSWORD)

    def _poll(self, fn, every: float):
        t0 = time.time()
        while time.time() - t0 < STAGE_TIMEOUT:
            value = fn()
            if value:
                return value, time.time() - t0
            time.sleep(every)
        return None, time.time() - t0

    def _stage(self, name: str, ok: bool, seconds: float, detail: str = ''):
        check(self.environment, 'BOSQICH', name, ok, detail or f"{STAGE_TIMEOUT} s ichida tugamadi", ms=seconds * 1000)
        return ok

    @task
    def pipeline(self):
        t_all = time.time()
        t0 = time.time()
        r = self.client.post('/api/user/upload-video/', files={'file': ('pipe.mp4', VIDEO_BYTES, 'video/mp4')},
                             data={'title': 'quvur'}, name='/api/user/upload-video/')
        if not self._stage('1. Yuklash (fayl serverga)', r.status_code == 201, time.time() - t0, f"{r.status_code}"):
            return
        with _lock:
            COUNTS['upload_201'] += 1
            VIDEOS_BY_OWNER[self.username].add(r.json()['id'])
        vid = r.json()['id']

        def video_ready():
            v = self.client.get(f'/api/videos/{vid}/', name='/api/videos/[id]/').json()
            return v if v.get('status') in ('ready', 'failed') else None
        v, dt = self._poll(video_ready, 1)
        if not self._stage("2. Konvertatsiya (16:9 -> 9:16)", bool(v) and v['status'] == 'ready', dt,
                           v and v.get('processing_error') or ''):
            return

        t0 = time.time()
        with self.client.post('/api/user/publish/', name='/api/user/publish/', catch_response=True) as r:
            if r.status_code != 202:
                r.failure(f"{r.status_code} {r.text[:120]}")
                return
            with _lock:
                COUNTS['publish_202'] += 1
        post_id = r.json().get('post_id')

        def status(pred):
            def fn():
                d = self.client.get('/api/user/publish-status/', name='/api/user/publish-status/').json()
                if d.get('post_id') != post_id:
                    return None
                return d if pred(d) else ('FAIL', d) if d.get('status') == 'failed' else None
            return fn
        d, _ = self._poll(status(lambda d: d.get('status') == 'published'), 2)
        ok = isinstance(d, dict)
        if not self._stage("3. Instagram'da chiqdi (navbat + container)", ok, time.time() - t0,
                           '' if ok else str(d[1].get('error') if d else '')[:150]):
            return
        with _lock:
            PUBLISHED_SEEN[self.username].add(post_id)
        _, dt = self._poll(status(lambda d: d.get('ai_explanation')), 2)
        self._stage("4. AI natijasi keldi (nashrdan keyin)", dt < STAGE_TIMEOUT, dt)
        _, dt = self._poll(status(lambda d: d.get('last_checked_at')), 3)
        self._stage("5. Birinchi statistika (nashrdan keyin)", dt < STAGE_TIMEOUT, dt)
        self._stage("JAMI: yuklashdan statistikagacha", True, time.time() - t_all)


@events.quitting.add_listener
def dump_counts(environment, **_):
    out = os.getenv('LT_OUT')
    if not out:
        return
    data = {
        'started_at': STARTED_AT,
        'finished_at': datetime.now(timezone.utc).isoformat(),
        'counts': COUNTS,
        'accounts': sorted({*POSTS_BY_OWNER, *VIDEOS_BY_OWNER, *LAST_SUMMARY, *PUBLISHED_SEEN}),
        'posts_seen': {u: sorted(ids) for u, ids in POSTS_BY_OWNER.items()},
        'published_seen': {u: sorted(ids) for u, ids in PUBLISHED_SEEN.items()},
        'last_summary': {u: {'posts_count': s['posts_count'], 'total_views': s['total_views']} for u, s in LAST_SUMMARY.items()},
    }
    Path(out, 'locust_counts.json').write_text(json.dumps(data, indent=1))
