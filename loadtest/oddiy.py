import random

from locust import HttpUser, between, task
from locust.exception import StopUser

PAROL = 'loadtest123'
ODAMLAR_SONI = 1000


def kirish(odam, username, parol):
    javob = odam.client.post('/api/token/', json={'username': username, 'password': parol})
    if javob.status_code != 200:
        raise StopUser()
    odam.client.headers['Authorization'] = 'Bearer ' + javob.json()['access']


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
