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
        import tracker.signals
