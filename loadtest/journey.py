"""
Bitta odam: ro'yxatdan o'tishdan sovg'agacha butun yo'l (12 qadam). ./loadtest.sh bitta

Yuk testi stack'ida (mock, http://localhost:8090) ishlaydi. Har qadam ✅/❌ va vaqt bilan chiqadi.
Biror qadam o'tmasa, keyingilari o'tkazib yuboriladi (ular oldingisiga bog'liq).
"""
import os
import sys
import time
import uuid
from pathlib import Path

import requests

HOST = os.getenv('LT_HOST', 'http://localhost:8090')
ADMIN = (os.getenv('LT_ADMIN', 'admin'), os.getenv('LT_ADMIN_PASSWORD', 'admin123'))
VIDEO = Path(__file__).parent / '.cache' / 'video_16x9.mp4'
TIMEOUT = 180  # bitta kutish qadami uchun maksimal soniya

s = requests.Session()
state: dict = {}
results: list[tuple[int, str, bool, float, str]] = []


def api(method: str, path: str, token: str | None = None, **kw) -> requests.Response:
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    return s.request(method, HOST + path, headers=headers, timeout=30, **kw)


def wait_for(fn, what: str, every: float = 1.0):
    deadline = time.time() + TIMEOUT
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    raise AssertionError(f"{TIMEOUT} s ichida {what} bo'lmadi")


def step(n: int, title: str):
    def deco(fn):
        def run():
            if results and not results[-1][2]:
                results.append((n, title, False, 0.0, "oldingi qadam o'tmagani uchun o'tkazib yuborildi"))
                return
            t0 = time.time()
            try:
                info = fn() or ''
                results.append((n, title, True, time.time() - t0, info))
            except Exception as exc:  # noqa: BLE001 - har qanday xato qadam natijasi sifatida ko'rsatiladi
                results.append((n, title, False, time.time() - t0, str(exc)[:160]))
        return run
    return deco


@step(1, "Ro'yxatdan o'tish")
def s1():
    state['username'] = f"bitta_{uuid.uuid4().hex[:8]}"
    state['password'] = 'Bitta-Parol-2026!'
    r = api('POST', '/api/register/', json={'name': 'Bitta Test', 'username': state['username'], 'password': state['password']})
    assert r.status_code == 201, f"{r.status_code} {r.text[:120]}"
    return state['username']


@step(2, "Kirish (login, JWT)")
def s2():
    r = api('POST', '/api/token/', json={'username': state['username'], 'password': state['password']})
    assert r.status_code == 200 and r.json().get('access'), f"{r.status_code} {r.text[:120]}"
    state['token'] = r.json()['access']
    state['admin'] = api('POST', '/api/token/', json={'username': ADMIN[0], 'password': ADMIN[1]}).json()['access']
    return f"rol: {r.json().get('role')}"


@step(3, "Profil ochildi")
def s3():
    r = api('GET', '/api/me/', state['token'])
    assert r.status_code == 200 and r.json()['username'] == state['username'], f"{r.status_code} {r.text[:120]}"


@step(4, "Video yuklandi (16:9, 8 s)")
def s4():
    with open(VIDEO, 'rb') as f:
        r = api('POST', '/api/user/upload-video/', state['token'],
                files={'file': ('bitta.mp4', f, 'video/mp4')}, data={'title': 'Bitta test videosi'})
    assert r.status_code == 201, f"{r.status_code} {r.text[:120]}"
    state['video_id'] = r.json()['id']
    return f"video #{state['video_id']}, {VIDEO.stat().st_size // 1024} KB"


@step(5, "Video tayyor (9:16 ga o'tkazildi)")
def s5():
    def ready():
        v = api('GET', f"/api/videos/{state['video_id']}/", state['token']).json()
        assert v['status'] != 'failed', f"video yaroqsiz: {v.get('processing_error')}"
        return v if v['status'] == 'ready' else None
    wait_for(ready, "video tayyor")


@step(6, "Instagram ulash havolasi")
def s6():
    r = api('GET', '/api/user/connect-instagram/', state['token'])
    assert r.status_code == 200 and r.json().get('link_token'), f"{r.status_code} {r.text[:120]}"
    state['link_token'] = r.json()['link_token']


@step(7, "Instagram ulandi (OAuth callback)")
def s7():
    r = api('GET', f"/oauth/callback/?code=dry_run&state={state['link_token']}", allow_redirects=False)
    assert r.status_code in (200, 302), f"{r.status_code} {r.text[:120]}"
    ig = api('GET', '/api/me/', state['token']).json().get('instagram_user') or {}
    assert ig.get('status') == 'connected', f"holat: {ig.get('status')}"


@step(8, "Joylash boshlandi (ulanish bilan avtomatik)")
def s8():
    # Loyiha oqimi: OAuth callback joylashni o'zi boshlaydi (views.instagram_callback -> publish_reels_task).
    d = wait_for(lambda: (x := api('GET', '/api/user/publish-status/', state['token']).json()).get('post_id') and x,
                 "post yaratilishi")
    state['post_id'] = d['post_id']
    return f"post #{d['post_id']}, holat: {d.get('status')}"


@step(9, "Instagram'da chiqdi (published)")
def s9():
    def published():
        d = api('GET', '/api/user/publish-status/', state['token']).json()
        assert d.get('status') != 'failed', f"joylash xatosi: {d.get('error')}"
        return d if d.get('status') == 'published' else None
    d = wait_for(published, "post published", every=2)
    state['post_id'] = d.get('post_id') or state['post_id']
    return d.get('permalink')


@step(10, "Statistika keldi (500 ko'rish)")
def s10():
    r = api('POST', '/api/dev/simulate-views/', state['admin'], json={'post_id': state['post_id'], 'views': 500})
    assert r.status_code == 200, f"simulate-views: {r.status_code} {r.text[:120]}"
    d = wait_for(lambda: (x := api('GET', '/api/me/summary/', state['token']).json())['total_views'] >= 500 and x, "500 ko'rish")
    return f"total_views={d['total_views']}"


@step(11, "Sovg'a berildi")
def s11():
    d = wait_for(lambda: (x := api('GET', '/api/me/prizes/', state['token']).json()) and x, "sovrin")
    items = d.get('results', d) if isinstance(d, dict) else d
    assert any(p.get('milestone') == 500 for p in items), f"500 marrali sovrin yo'q: {str(items)[:120]}"
    return f"{len(items)} ta sovrin"


@step(12, "Bildirishnoma keldi")
def s12():
    def has_prize_note():
        d = api('GET', '/api/me/notifications/', state['token']).json()
        items = d.get('results', d) if isinstance(d, dict) else d
        return [n for n in items if n.get('kind') == 'prize']
    notes = wait_for(has_prize_note, "sovrin bildirishnomasi")
    return notes[0].get('message', '')[:70]


if __name__ == '__main__':
    if not VIDEO.exists():
        sys.exit(f"XATO: {VIDEO} yo'q. Avval prepare ishga tushsin (./loadtest.sh bitta o'zi qiladi).")
    t_start = time.time()
    for fn in (s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12):
        fn()
    print(f"\n{'#':>3}  {'Qadam':<46}{'Natija':<8}{'Vaqt':>8}  Izoh")
    for n, title, ok, dt, info in results:
        print(f"{n:>3}  {title:<46}{'✅' if ok else '❌':<8}{dt:>7.1f}s  {info}")
    passed = sum(1 for r in results if r[2])
    print(f"\nNATIJA: {passed}/12 qadam ✅, jami {time.time() - t_start:.1f} s")
    sys.exit(0 if passed == 12 else 1)
