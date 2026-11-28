import itertools
import random
import time
from pathlib import Path

from locust import HttpUser, between, task, events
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
import itertools
import time
from pathlib import Path

from locust import HttpUser, between, events, task
from locust.exception import StopUser

PAROL = 'loadtest123'
VIDEO = (Path(__file__).parent / '.cache' / 'video_16x9.mp4').read_bytes()
raqam = itertools.count(1)
natija = {'yuklandi': 0, 'rad_etildi': 0, 'boshlandi': 0, 'sabablar': {}}


class VideoYuklovchi(HttpUser):
    wait_time = between(5, 10)

    def on_start(self):
        username = 'lt' + str(next(raqam))
        javob = self.client.post('/api/token/', json={'username': username, 'password': PAROL})
        if javob.status_code != 200:
            raise StopUser()
        self.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']

    @task
    def video_yuklash(self):
        with self.client.post('/api/user/upload-video/',
                              files={'file': ('test.mp4', VIDEO, 'video/mp4')},
                              data={'title': 'yuk testi'},
                              catch_response=True) as javob:
            if javob.status_code in (200, 201):
                natija['yuklandi'] += 1
                javob.success()
            elif javob.status_code == 400:
                natija['rad_etildi'] += 1
                sabab = javob.text[:80]
                natija['sabablar'][sabab] = natija['sabablar'].get(sabab, 0) + 1
                javob.success()
            else:
                javob.failure(str(javob.status_code) + ' ' + javob.text[:100])


@events.test_start.add_listener
def boshlandi(environment, **kwargs):
    natija.update(yuklandi=0, rad_etildi=0, boshlandi=time.time(), sabablar={})


@events.test_stop.add_listener
def tugadi(environment, **kwargs):
    daqiqa = max((time.time() - natija['boshlandi']) / 60, 0.01)
    print('\n=== VIDEO YUKLASH ===')
    print('Qabul qilindi:', natija['yuklandi'], 'ta video')
    print('Daqiqasiga:', round(natija['yuklandi'] / daqiqa, 1), 'ta video')
    print('Rad etildi:', natija['rad_etildi'])
    for sabab, soni in natija['sabablar'].items():
        print('  ', soni, 'x', sabab)
