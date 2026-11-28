import itertools
import random
import time
from pathlib import Path

from locust import HttpUser, between, task, events

PAROL = 'parol123'
ODAMLAR_SONI = 1000


class Odam(HttpUser):
    weight = 20
    wait_time = between(2, 5)

    def on_start(self):
        username = 'lt_' + str(random.randrange(0, ODAMLAR_SONI, 2))
        javob = self.client.post('/api/auth/login/', json={'username': username, 'password': PAROL})
        self.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']

    @task(5)
    def bosh_sahifa(self):
        self.client.get('/api/me/dashboard/')

    @task(3)
    def videolarim(self):
        self.client.get('/api/me/videos/?page=1', name='/api/me/videos/')

    @task(1)
    def sovgalar(self):
        self.client.get('/api/me/prizes/')

    @task(1)
    def joylash(self):
        with self.client.post('/api/me/upload/', data={'caption': '#aksiya'}, catch_response=True) as javob:
            if javob.status_code in (201, 400):
                javob.success()


class Admin(HttpUser):
    weight = 1
    wait_time = between(3, 8)

    def on_start(self):
        javob = self.client.post('/api/auth/login/', json={'username': 'lt_admin', 'password': PAROL})
        self.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']

    @task(3)
    def bosh_sahifa(self):
        self.client.get('/api/admin/dashboard/')

    @task(1)
    def userlar(self):
        self.client.get('/api/admin/users/?page=1', name='/api/admin/users/')



video_papka = Path(__file__).parent / 'loadtest_media' / 'test_videos'
videolar = [f.read_bytes() for f in sorted(video_papka.glob('*.mp4'))] if video_papka.exists() else []
videoraqam = itertools.count(0, 2)
natija = {'yuklandi': 0, 'rad_etildi': 0, 'boshlandi': 0, 'sabablar': {}}


class VideoYuklovchi(HttpUser):
    weight = 2
    wait_time = between(5, 10)

    def on_start(self):
        username = 'lt_' + str(next(videoraqam))
        javob = self.client.post('/api/auth/login/', json={'username': username, 'password': PAROL})
        self.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']

    @task
    def video_yuklash(self):
        if not videolar:
            return
        with self.client.post('/api/me/upload/', name='/api/me/upload/ (video fayl)',
                              data={'caption': "O'z videom #aksiya"},
                              files={'file': ('test.mp4', random.choice(videolar), 'video/mp4')},
                              catch_response=True) as javob:
            if javob.status_code == 201:
                natija['yuklandi'] += 1
                javob.success()
            elif javob.status_code == 400:
                natija['rad_etildi'] += 1
                sabab = javob.text[:80]
                natija['sabablar'][sabab] = natija['sabablar'].get(sabab, 0) + 1
                javob.success()


@events.test_start.add_listener
def boshlandi(environment, **kwargs):
    natija.update(yuklandi=0, rad_etildi=0, boshlandi=time.time(), sabablar={})


@events.test_stop.add_listener
def tugadi(environment, **kwargs):
    daqiqa = max((time.time() - natija['boshlandi']) / 60, 0.01)
    print('\n=== VIDEO YUKLASH ===')
    print('Qabul qilindi:', natija['yuklandi'], 'ta video')
    print('Daqiqasiga:', round(natija['yuklandi'] / daqiqa, 1), 'ta video')
    print('Rad etildi (limit/cooldown):', natija['rad_etildi'])
    for sabab, soni in natija['sabablar'].items():
        print('  ', soni, 'x', sabab)