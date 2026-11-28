import itertools
import random
import time
from pathlib import Path

from locust import HttpUser, between, events, task

PAROL = 'loadtest123'
ODAMLAR_SONI = 1000


def kirish(odam, username, parol):
    javob = odam.client.post('/api/token/', json={'username': username, 'password': parol})
    if javob.status_code != 200:
        print('LOGIN XATO', username, javob.status_code, javob.text[:150])
        odam.stop()
        return False
    odam.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']
    return True


class Odam(HttpUser):
    weight = 20
    wait_time = between(2, 5)

    def on_start(self):
        kirish(self, 'lt' + str(random.randint(1, ODAMLAR_SONI)), PAROL)

    @task(5)
    def bosh_sahifa(self):
        self.client.get('/api/me/summary/')

    @task(3)
    def postlarim(self):
        self.client.get('/api/me/posts/')

    @task(2)
    def xabarlar(self):
        self.client.get('/api/me/notifications/')

    @task(1)
    def sovgalar(self):
        self.client.get('/api/me/prizes/')

    @task(2)
    def joylash_holati(self):
        self.client.get('/api/user/publish-status/')

    @task(1)
    def joylash(self):
        with self.client.post('/api/user/publish/', catch_response=True) as javob:
            if javob.status_code in (202, 409, 429):
                javob.success()


class Admin(HttpUser):
    weight = 1
    wait_time = between(3, 8)

    def on_start(self):
        kirish(self, 'admin', 'admin123')

    @task(3)
    def bosh_sahifa(self):
        self.client.get('/api/admin/summary/')

    @task(1)
    def userlar(self):
        self.client.get('/api/admin/users/?page=1', name='/api/admin/users/')


# ---------- Nechta user, nechta video yuklay oladi ----------

VIDEO_PAPKA = Path(__file__).parent / 'loadtest_media' / 'test_videos'
VIDEOLAR = [f.read_bytes() for f in sorted(VIDEO_PAPKA.glob('*.mp4'))] if VIDEO_PAPKA.exists() else []
video_raqam = itertools.count(1)
natija = {'boshlandi': 0, 'odamlar': {}, 'rad_etildi': 0, 'sabablar': {}}


class VideoYuklovchi(HttpUser):
    weight = 2
    wait_time = between(5, 10)

    def on_start(self):
        self.username = 'lt' + str(next(video_raqam))
        kirish(self, self.username, PAROL)

    @task
    def video_yuklash(self):
        if not VIDEOLAR:
            print("Video yo'q: loadtest_media/test_videos/ papkasiga .mp4 qo'ying")
            self.stop()
            return
        with self.client.post('/api/user/upload-video/', name='/api/user/upload-video/',
                              files={'file': ('test.mp4', random.choice(VIDEOLAR), 'video/mp4')},
                              data={'title': 'yuk testi'},
                              catch_response=True) as javob:
            if javob.status_code in (200, 201):
                natija['odamlar'][self.username] = natija['odamlar'].get(self.username, 0) + 1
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
    natija.update(boshlandi=time.time(), odamlar={}, rad_etildi=0, sabablar={})


@events.test_stop.add_listener
def tugadi(environment, **kwargs):
    if not natija['odamlar'] and not natija['rad_etildi']:
        return
    daqiqa = max((time.time() - natija['boshlandi']) / 60, 0.01)
    jami = sum(natija['odamlar'].values())
    print('\n=== NECHTA USER, NECHTA VIDEO ===')
    print('Video yuklagan userlar:', len(natija['odamlar']))
    print('Jami yuklangan video:', jami)
    print('Daqiqasiga:', round(jami / daqiqa, 1), 'ta video')
    if natija['odamlar']:
        print("Bitta user eng ko'pi bilan:", max(natija['odamlar'].values()), 'ta video')
    print('Rad etildi:', natija['rad_etildi'])
    for sabab, soni in natija['sabablar'].items():
        print('  ', soni, 'x', sabab)
