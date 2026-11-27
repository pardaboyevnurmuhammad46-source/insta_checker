from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class TrackerConfig(AppConfig):
    name = 'tracker'

    def ready(self):
        is_mock = getattr(settings, 'INSTAGRAM_MODE', 'real') == 'mock' or getattr(settings, 'INSTAGRAM_DRY_RUN', False)
        # LOADTEST_ALLOW_MOCK=1: faqat yuk testi uchun (loadtest/run_stages.sh o'zi yoqadi va test tugagach o'chiradi).
        # DEBUG=True yuk testini buzadi (har bir SQL xotiraga yoziladi), shuning uchun alohida aniq ruxsat.
        allow_loadtest = getattr(settings, 'LOADTEST_ALLOW_MOCK', False)
        if is_mock and not getattr(settings, 'DEBUG', False) and not allow_loadtest:
            raise ImproperlyConfigured(
                "Xavfsizlik xatosi: Soxta rejim (INSTAGRAM_MODE='mock' / INSTAGRAM_DRY_RUN=True) "
                "ishlab chiqarish rejimida (DEBUG=False) ishlatilishi mumkin emas! "
                "Iltimos, INSTAGRAM_MODE='real' qiling yoki sinov uchun DEBUG=True rejimini yoqing."
            )
        if is_mock:
            _block_instagram_http()
        import tracker.signals


INSTAGRAM_HOSTS = ('graph.instagram.com', 'api.instagram.com', 'www.instagram.com', 'rupload.facebook.com', 'graph.facebook.com')


def _block_instagram_http():
    """Mock rejimda Instagram/Meta'ga haqiqiy HTTP so'rov ketmasligini kafolatlaydi.

    Kodning biror joyi mock client'ni chetlab o'tib to'g'ridan-to'g'ri requests chaqirsa (oldin
    sync_user_media shunday qilardi va soxta tokenlar Instagram'ga ketib, akkauntlar 'needs_reauth'
    bo'lardi), so'rov tarmoqqa chiqmaydi: ConnectionError ko'tariladi va logga yoziladi.
    """
    import logging
    from urllib.parse import urlsplit

    import requests

    if getattr(requests.Session.send, '_instagram_blocked', False):
        return
    original_send = requests.Session.send
    log = logging.getLogger('tracker.mock_guard')

    def guarded_send(self, request, **kwargs):
        host = urlsplit(request.url).hostname or ''
        if host in INSTAGRAM_HOSTS:
            log.error("Mock rejimda haqiqiy Instagram so'rovi bloklandi: %s %s", request.method, host + urlsplit(request.url).path)
            raise requests.ConnectionError(f"Mock rejim: {host} ga haqiqiy so'rov taqiqlangan")
        return original_send(self, request, **kwargs)

    guarded_send._instagram_blocked = True
    requests.Session.send = guarded_send
