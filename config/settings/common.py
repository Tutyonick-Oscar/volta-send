from pathlib import Path
from decouple import config, Csv

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
# voltasend/
APPS_DIR = BASE_DIR / "voltasend"

DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PART_APPS = [
    'cities_light',
    "django_celery_beat",
    "django_celery_results",
    "corsheaders",
    "django_filters",
]

LOCAL_APPS = [
    "voltasend.apps.core",
    "voltasend.apps.catalog",
    "voltasend.apps.addresses",
    "voltasend.apps.audit",
    "voltasend.apps.compliance",
    "voltasend.apps.ledger",
    "voltasend.apps.lightning",
    "voltasend.apps.notifications",
    "voltasend.apps.pricing",
    "voltasend.apps.quotes",
    "voltasend.apps.rails",
    "voltasend.apps.transfers",
    "voltasend.apps.treasury",
]   

INSTALLED_APPS = DJANGO_APPS + THIRD_PART_APPS + LOCAL_APPS

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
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
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}



AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True
    
STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'static'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

from config.fragments.celery import * #noqa
from config.fragments.corsheaders import * #noqa
from config.fragments.logging import * #noqa
from config.fragments.restframework import * #noqa

STORAGES = {
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}


MAILERS = {
    'default': {
        'BACKEND': "django.core.mail.backends.smtp.EmailBackend",
    },
}

if USE_TZ:
    CELERY_TIMEZONE = TIME_ZONE

# realtime (Django Channels), on the same Redis as Celery
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [REDIS_URL]},  # noqa: F405
    },
}
