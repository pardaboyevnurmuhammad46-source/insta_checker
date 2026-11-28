"""
InstaChecker sozlamalari.
Barcha qiymatlar .env faylidan (yoki Docker muhitidan) olinadi.
"""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Docker ichida muhit o'zgaruvchilari ustun turadi (override=False)
load_dotenv(BASE_DIR / '.env', override=False)


def env(key, default=''):
    return os.getenv(key, default)


def env_bool(key, default=False):
    return str(os.getenv(key, str(default))).lower() in ('1', 'true', 'yes', 'on')


def env_int(key, default):
    try:
        return int(os.getenv(key, default))
    except (TypeError, ValueError):
        return int(default)


def env_list(key, default=''):
    return [x.strip() for x in env(key, default).split(',') if x.strip()]


# --- Asosiy ---
SECRET_KEY = env('SECRET_KEY', 'dev-only-insecure-key-change-me')
DEBUG = env_bool('DEBUG', False)

PUBLIC_BASE_URL = env('PUBLIC_BASE_URL', 'http://localhost').rstrip('/')

ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', '*') or ['*']
for _h in ('localhost', '127.0.0.1', 'web'):
    if '*' not in ALLOWED_HOSTS and _h not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_h)

CSRF_TRUSTED_ORIGINS = list({
    PUBLIC_BASE_URL,
    'http://localhost', 'http://127.0.0.1',
    'http://localhost:8080', 'http://127.0.0.1:8080',
    'http://localhost:8000', 'http://127.0.0.1:8000',
})
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'rest_framework',
    'tracker',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {
        'context_processors': [
            'django.template.context_processors.request',
            'django.contrib.auth.context_processors.auth',
            'django.contrib.messages.context_processors.messages',
        ],
    },
}]

# --- Ma'lumotlar bazasi ---
_db_engine = env('DB_ENGINE', 'postgresql' if env('DB_HOST') else 'sqlite3')
if 'sqlite' in _db_engine:
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }}
else:
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME', 'insta_checker'),
        'USER': env('DB_USER', 'postgres'),
        'PASSWORD': env('DB_PASSWORD', 'postgres'),
        'HOST': env('DB_HOST', 'localhost'),
        'PORT': env('DB_PORT', '5432'),
        'CONN_MAX_AGE': 60,
        'CONN_HEALTH_CHECKS': True,
    }}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# redis test
REDIS_URL = env('REDIS_URL', 'redis://localhost:6379')
CACHES = {'default': {
    'BACKEND': 'django.core.cache.backends.redis.RedisCache',
    'LOCATION': f'{REDIS_URL}/1',
    'OPTIONS': {'socket_connect_timeout': 3, 'socket_timeout': 3},
}}
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework_simplejwt.authentication.JWTAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 50,
    # 'DEFAULT_THROTTLE_RATES': {'login': '10/min', 'register': '10/hour'},
    'DEFAULT_THROTTLE_RATES': {
        'login': env('LOGIN_RATE', '10/min'),
        'register': env('REGISTER_RATE', '30/hour'),
    },
    'NUM_PROXIES': env_int('NUM_PROXIES', 2),
}
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    # admin panelda  1 soatda nechta user kirdi
    'UPDATE_LAST_LOGIN': True,
}
POST_COOLDOWN_SECONDS = env_int('POST_COOLDOWN_SECONDS', 300)
MAX_POSTS_PER_USER_PER_DAY = env_int('MAX_POSTS_PER_USER_PER_DAY', 50)
FIRST_CHECK_SECONDS = env_int('FIRST_CHECK_SECONDS', 3600)
# sovg'a bosqichlari
PRIZE_MILESTONES = [int(x) for x in env_list('PRIZE_MILESTONES', '500,1000,5000')]
# video faqat ai tekshirganda otadi
PRIZE_REQUIRE_AI_PASS = env_bool('PRIZE_REQUIRE_AI_PASS', True)
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 6}},
]

# til vaqt
LANGUAGE_CODE = 'uz'
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True

# ststik mediys ngnix qiladi
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

MAX_VIDEO_SIZE_MB = env_int('MAX_VIDEO_SIZE_MB', 100)
# katta fayllar diskda yozish
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# celery credits
# natijalar kerak emas, holat DB da saqlanadi
CELERY_BROKER_URL = env('CELERY_BROKER_URL', f'{REDIS_URL}/0')
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
# worker yiqilsa vazifa yo'qolmaydi
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# CELERY_BROKER_TRANSPORT_OPTIONS = {'visibility_timeout': 7200}
CELERY_BROKER_TRANSPORT_OPTIONS = {
    # countdown (1 soat) dan katta bo'lsin
    'visibility_timeout': 7200,
    # Redisga ulanib bolmasa web osilib qolmasin
    'socket_connect_timeout': 5,
    'socket_timeout': 10,
}
CELERY_BROKER_CONNECTION_TIMEOUT = 5
# navbat qoyish
CELERY_TASK_PUBLISH_RETRY_POLICY = {'max_retries': 3, 'interval_start': 0, 'interval_step': 1, 'interval_max': 2}
CELERY_TASK_ROUTES = {
    'tracker.tasks.publish_post': {'queue': 'publish'},        # tez bo'lishi kerak
    'tracker.tasks.retry_stuck_posts': {'queue': 'publish'},
    'tracker.tasks.prepare_video': {'queue': 'ai'},            # og'ir: ffmpeg + Whisper
    'tracker.tasks.analyze_post': {'queue': 'ai'},             # Whisper + Claude
}
CELERY_TASK_DEFAULT_QUEUE = 'checks'                         # tekshiruv sovga token
CELERY_BEAT_SCHEDULE = {
    'schedule-due-checks': {'task': 'tracker.tasks.schedule_due_checks', 'schedule': 60.0},
    'refresh-tokens': {'task': 'tracker.tasks.refresh_tokens', 'schedule': 24 * 3600.0},
    'refresh-followers': {'task': 'tracker.tasks.refresh_followers', 'schedule': 24 * 3600.0},
    'retry-stuck-posts': {'task': 'tracker.tasks.retry_stuck_posts', 'schedule': 30 * 60.0},
}

# --- Instagram ---
# INSTAGRAM_MODE=fake soxta akkaunt
# INSTAGRAM_MODE=real  -> haqiyqiy test uchun
INSTAGRAM_MODE = env('INSTAGRAM_MODE', 'fake').lower()
INSTAGRAM_APP_ID = env('INSTAGRAM_APP_ID')
INSTAGRAM_APP_SECRET = env('INSTAGRAM_APP_SECRET')
INSTAGRAM_REDIRECT_URI = env('INSTAGRAM_REDIRECT_URI', f'{PUBLIC_BASE_URL}/instagram/callback/')
TOKEN_ENCRYPTION_KEY = env('TOKEN_ENCRYPTION_KEY')

# --- AI / xabar ---
# Ovoz -> matn: serverning o'zida faster-whisper (kalit kerak emas). OPENAI_API_KEY bo'lsa OpenAI Whisper API.
OPENAI_API_KEY = env('OPENAI_API_KEY')
WHISPER_MODEL = env('WHISPER_MODEL', 'small')
WHISPER_LANGUAGE = env('WHISPER_LANGUAGE', '')
ANTHROPIC_API_KEY = env('ANTHROPIC_API_KEY')
CLAUDE_MODEL = env('CLAUDE_MODEL', 'claude-opus-5-5')
TELEGRAM_BOT_TOKEN = env('TELEGRAM_BOT_TOKEN')    # sovg'a xabari userga telegramdan boradi

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': 'INFO'},
}
