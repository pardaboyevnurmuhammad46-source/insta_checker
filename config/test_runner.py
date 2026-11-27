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
        with patch('requests.adapters.HTTPAdapter.send', _blocked_send):
            return super().run_tests(*args, **kwargs)
