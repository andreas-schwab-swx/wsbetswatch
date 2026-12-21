"""
Django settings for wsbetswatch_django project.

Base settings shared across all environments.
Environment-specific settings are in settings_dev.py and settings_prod.py.

All configuration must be provided via environment variables.
Missing required environment variables will raise an error.
"""

import os
from pathlib import Path

import environ


# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent


# Initialize environment variables; all values must be explicitly set
env = environ.Env()


# Required environment variables check
# Throws error if any required vars are missing
REQUIRED_ENV_VARS = [
    'SECRET_KEY',
    'ALLOWED_HOSTS',
    'CSRF_TRUSTED_ORIGINS',
    'CORS_ALLOWED_ORIGINS',
    'DB_NAME',
    'DB_USER',
    'DB_PASSWORD',
    'DB_HOST',
    'DB_PORT',
    'REDDIT_CLIENT_ID',
    'REDDIT_CLIENT_SECRET',
    'REDDIT_USER_AGENT',
    'DATA_DIR',
    'LOG_DIR',
    'ADMIN_EMAIL',
    'SERVER_EMAIL',
    'DEFAULT_FROM_EMAIL',
]


def check_required_env_vars(required_env_vars=REQUIRED_ENV_VARS):
    """
    Stop the start when a required environment variable is missing or empty.

    Args:
        required_env_vars: Names of the variables that must be set and non-empty

    Raises:
        ValueError: Naming every missing or empty variable
    """
    missing = [var for var in required_env_vars if not os.environ.get(var)]
    if missing:
        raise ValueError(f"Required environment variables missing or empty: {', '.join(missing)}")


check_required_env_vars(REQUIRED_ENV_VARS)


# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env('SECRET_KEY')


# Host names Django answers to, comma-separated in the environment
# (dev: localhost, wsbetswatch.local and the nip.io names; prod: the domain)
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',

    # Project apps
    'stocks',
    'reddit',
    'analysis',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'wsbetswatch_django.middleware.TimezoneMiddleware',
]

ROOT_URLCONF = 'wsbetswatch_django.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR / 'wsbetswatch_django' / 'templates',  # Project-wide templates
            BASE_DIR / 'reddit' / 'templates',               # App-specific templates (legacy)
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'wsbetswatch_django.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST': env('DB_HOST'),
        'PORT': env('DB_PORT'),
        'CONN_MAX_AGE': 600,  # Keep connections alive for 10 minutes
        'OPTIONS': {
            'connect_timeout': 300,
        },
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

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


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Europe/Vienna'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# CORS settings
CORS_ORIGIN_ALLOW_ALL = False
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = env.list('CORS_ALLOWED_ORIGINS')

# CSRF Cookie settings
CSRF_COOKIE_NAME = "csrftoken"
CSRF_COOKIE_HTTPONLY = False

# Origins a form may be posted from: scheme, host and, when it is not the
# default, the port the browser sends in its Origin header (dev: :8443)
CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS')


# Reddit API Configuration
REDDIT_CLIENT_ID = env('REDDIT_CLIENT_ID')
REDDIT_CLIENT_SECRET = env('REDDIT_CLIENT_SECRET')
REDDIT_USER_AGENT = env('REDDIT_USER_AGENT')
# Optional: a script app logs in with them; without them the API is read-only
REDDIT_USERNAME = env('REDDIT_USERNAME', default='')
REDDIT_PASSWORD = env('REDDIT_PASSWORD', default='')


# Email: error mails go to ADMINS. The LOGGING of settings_dev.py and
# settings_prod.py replaces Django's default handlers, so each wires the
# mail up again: its mail_admins handler on django.request mails every
# unhandled exception (HTTP 500) when DEBUG is off, without the settings
# (error_reporting.py). The mailer itself is MAILERS, set per environment:
# Django 6.1 deprecates EMAIL_BACKEND, EMAIL_HOST and the other connection
# settings in its favour.
ADMINS = [env('ADMIN_EMAIL')]
SERVER_EMAIL = env('SERVER_EMAIL')
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL')
EMAIL_SUBJECT_PREFIX = '[wsbetswatch] '


# Data directories
DATA_DIR = env('DATA_DIR')

# Log directory: the file handlers of settings_dev.py and settings_prod.py write here
LOG_DIR = env('LOG_DIR')

# A test run's own log directory outranks the configured one: a --parallel
# worker process loads the settings fresh and never runs the project
# runner's setup, so this is its only redirect, read before settings_dev.py
# and settings_prod.py build their LOGGING filenames from LOG_DIR. The
# variable exists only inside the process tree of a test run
# (wsbetswatch_django/test_runner.py exports it).
LOG_DIR = os.environ.get('WSBETSWATCH_TEST_LOG_DIR', LOG_DIR)

# Every test run, in dev and in the deploy, logs into its own directory and
# never into the real log files (wsbetswatch_django/test_runner.py)
TEST_RUNNER = 'wsbetswatch_django.test_runner.WsbTestRunner'
