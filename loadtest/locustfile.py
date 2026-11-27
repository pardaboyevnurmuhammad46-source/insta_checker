"""
Insta Checker yuk testi (sayt/API tomoni).

Faqat INSTAGRAM_MODE=mock da ishlating: loadtest/run_stages.sh hammasini o'zi sozlaydi.
Instagram'ga joylash tezligini Locust o'lchamaydi, uni loadtest/publish_monitor.sh SQL bilan o'lchaydi.

Qo'lda ishga tushirish:
    ./venv/bin/locust -f loadtest/locustfile.py --host http://localhost:8080 \
        --headless -u 100 -r 10 -t 5m --csv loadtest/results/natija100
"""
import itertools
import os

from locust import HttpUser, between, task
from locust.exception import StopUser

USER_COUNT = int(os.getenv("LOADTEST_USERS", "1000"))
PASSWORD = os.getenv("LOADTEST_PASSWORD", "loadtest123")
ADMIN_USERNAME = os.getenv("LOADTEST_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("LOADTEST_ADMIN_PASSWORD", "admin123")

# Har bir Locust user alohida akkaunt oladi (loadtest1, loadtest2, ...).
# Hamma bitta akkauntdan publish qilsa, 409/cooldown'ga urilib natija buziladi.
_account_counter = itertools.count(0)


def login(user: HttpUser, username: str, password: str) -> None:
    # Login on_start'da bir marta: haqiqiy user ham bir marta kirib, keyin panelda ishlaydi.
    # Task qilinsa, sekin parol hash'i (~300 ms) butun natijani buzadi.
    with user.client.post(
        "/api/token/",
        json={"username": username, "password": password},
        name="/api/token/",
        catch_response=True,
    ) as res:
        if res.status_code != 200:
            res.failure(f"login {username}: {res.status_code} {res.text[:120]}")
            raise StopUser()
        user.client.headers["Authorization"] = f"Bearer {res.json()['access']}"


class PanelUser(HttpUser):
    """Oddiy foydalanuvchi: /app paneli (frontend shu endpointlarni chaqiradi)."""
    weight = 20
    wait_time = between(2, 5)

    def on_start(self):
        n = next(_account_counter) % USER_COUNT + 1
        login(self, f"loadtest{n}", PASSWORD)

    @task(10)
    def summary(self):
        self.client.get("/api/me/summary/")

    @task(5)
    def posts(self):
        self.client.get("/api/me/posts/")

    @task(3)
    def notifications(self):
        self.client.get("/api/me/notifications/")

    @task(2)
    def prizes(self):
        self.client.get("/api/me/prizes/")

    @task(3)
    def publish_status(self):
        # Frontend joylash paytida shu endpointni har 2 soniyada so'raydi
        self.client.get("/api/user/publish-status/")

    @task(1)
    def publish(self):
        # Payload kerak emas: video get_video_for_user() orqali serverda tanlanadi.
        with self.client.post("/api/user/publish/", name="/api/user/publish/", catch_response=True) as res:
            if res.status_code == 202:
                res.success()  # navbatga qo'yildi
            elif res.status_code in (409, 429):
                res.success()  # 409: jarayonda post bor, 429: kunlik limit. Biznes qoidasi, server xatosi emas
            else:
                # 400 bu loyihada SOZLASH xatosi: Instagram ulanmagan yoki video yo'q/tayyor emas.
                # Muvaffaqiyat deb sanalmaydi, aks holda test publishni umuman o'lchamay qoladi.
                res.failure(f"{res.status_code} {res.text[:120]}")


class AdminUser(HttpUser):
    """Administrator: /admin-panel."""
    weight = 1
    wait_time = between(3, 8)

    def on_start(self):
        login(self, ADMIN_USERNAME, ADMIN_PASSWORD)

    @task(3)
    def summary(self):
        self.client.get("/api/admin/summary/")

    @task(1)
    def users_list(self):
        self.client.get("/api/admin/users/?page=1", name="/api/admin/users/")

    @task(1)
    def posts_list(self):
        self.client.get("/api/admin/posts/?page=1", name="/api/admin/posts/")
