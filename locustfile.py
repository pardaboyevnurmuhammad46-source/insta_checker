import random

from locust import HttpUser, between, task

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