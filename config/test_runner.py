"""Testlar uchun izolyatsiyalangan runner.

Testlar paytida haqiqiy tarmoq so'rovlari (Instagram, OpenAI) taqiqlanadi:
mock qilinmagan har qanday HTTP so'rov darhol xato beradi. Shu bilan
test natijasi .env yoki internet holatiga bog'liq bo'lmaydi.
"""
from unittest.mock import patch

import requests
from django.test.runner import DiscoverRunner


class NetworkBlockedError(requests.ConnectionError):
    pass


def _blocked_send(self, request, *args, **kwargs):
    raise NetworkBlockedError(f"Testda real tarmoq so'rovi taqiqlangan: {request.method} {request.url}")


class NoNetworkTestRunner(DiscoverRunner):
    def run_tests(self, *args, **kwargs):
        self._flush_test_redis()
        with patch('requests.adapters.HTTPAdapter.send', _blocked_send):
            return super().run_tests(*args, **kwargs)

    @staticmethod
    def _flush_test_redis():
        """Test Redis bazasi (settings TESTING: db 15) har safar toza: oldingi ishga tushirishdan
        qolgan kalitlar (masalan sync:pending:<id>) bir xil ID'li yangi test obyektlariga ta'sir qilmasin."""
        from django.conf import settings
        url = getattr(settings, 'REDIS_CACHE_URL', '')
        if url.endswith('/15'):
            import redis
            try:
                redis.Redis.from_url(url).flushdb()
            except redis.RedisError:
                pass
