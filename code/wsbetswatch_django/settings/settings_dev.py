"""
Development settings for wsbetswatch_django project.

These settings are suitable for local development only.
"""

from .settings import *

# Development-specific apps
INSTALLED_APPS.append('django_extensions')


# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True


ALLOWED_HOSTS = [
    'localhost',
    '127.0.0.1',
    'wsbetswatch.local',
]

# Database settings for development - close connections after each request
DATABASES['default']['CONN_MAX_AGE'] = 0

# CORS settings for development
CORS_ALLOWED_ORIGINS = [
    'http://localhost',
    'http://localhost:8000',
    'https://localhost',
    'https://localhost:8000',
    'http://wsbetswatch.local',
    'https://wsbetswatch.local',
]

# CSRF Trusted Origins
CSRF_TRUSTED_ORIGINS = [
    'http://localhost',
    'http://localhost:8000',
    'https://localhost',
    'https://localhost:8000',
    'https://127.0.0.1',
    'http://wsbetswatch.local',
    'https://wsbetswatch.local',
]

# CSRF Cookie settings for development
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = False

# Security settings for development
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
X_FRAME_OPTIONS = 'SAMEORIGIN'






# Email: the dev stack has no mail server, mails are printed to the console
MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.console.EmailBackend',
    },
}

# Static files configuration
STATIC_ROOT = env('STATIC_ROOT', default=str(BASE_DIR / 'staticfiles'))

# Media files configuration
MEDIA_URL = '/media/'
MEDIA_ROOT = env('MEDIA_ROOT', default=str(BASE_DIR / 'media'))

# Logging configuration for development (LOG_DIR from settings.py)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{message}',
            'style': '{',
        },
        'simple': {
            'format': '{message}',
            'style': '{',
        },
        'compact': {
            'format': '{message}',
            'style': '{',
        },
    },
    'handlers': {
        # Only logrotate rotates (docker/config/logrotate/wsbetswatch_app);
        # WatchedFileHandler reopens the file it moved
        'file': {
            'level': 'DEBUG',
            'class': 'logging.handlers.WatchedFileHandler',
            'delay': True,
            'filename': f'{LOG_DIR}/app.log',
            'formatter': 'verbose',
        },
        'console': {
            'level': 'DEBUG',
            'class': 'logging.StreamHandler',
            'formatter': 'compact',
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'reddit': {
            'handlers': ['console', 'file'],
            'level': 'DEBUG',
            'propagate': False,
        },
        'stocks': {
            'handlers': ['console', 'file'],
            'level': 'DEBUG',
            'propagate': False,
        },
        'analysis': {
            'handlers': ['console', 'file'],
            'level': 'DEBUG',
            'propagate': False,
        },
    },
}
