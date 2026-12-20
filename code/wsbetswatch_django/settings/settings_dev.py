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

# The dev stack is reached only through nginx on port 8443 (443 belongs to
# swxtrader's stack on the same Mac). The browser sends that port in its
# Origin header, so every origin below carries it.

# CORS settings for development
CORS_ALLOWED_ORIGINS = [
    'https://localhost:8443',
    'https://127.0.0.1:8443',
    'https://wsbetswatch.local:8443',
]

# CSRF Trusted Origins
CSRF_TRUSTED_ORIGINS = [
    'https://localhost:8443',
    'https://127.0.0.1:8443',
    'https://wsbetswatch.local:8443',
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
