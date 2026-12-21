"""
Development settings for wsbetswatch_django project.

These settings are suitable for local development only.
"""

from .settings import *

# Development-specific apps
INSTALLED_APPS.append('django_extensions')


# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True


# Hosts and origins come from docker/.env (settings.py). The dev stack is
# reached only through nginx on port 8443 (443 belongs to swxtrader's stack
# on the same Mac), so every origin there carries :8443.

# Database settings for development - close connections after each request
DATABASES['default']['CONN_MAX_AGE'] = 0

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
    'filters': {
        'require_debug_false': {
            '()': 'django.utils.log.RequireDebugFalse',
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
        # Django's error mail to ADMINS, the same entry as in
        # settings_prod.py; its reporter leaves the settings out of the
        # mail. With DEBUG on the error page shows instead, the tests
        # (DEBUG off) send it to their outbox
        'mail_admins': {
            'level': 'ERROR',
            'class': 'django.utils.log.AdminEmailHandler',
            'filters': ['require_debug_false'],
            'reporter_class': 'wsbetswatch_django.error_reporting.SafeExceptionReporter',
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': 'INFO',
    },
    'loggers': {
        # Replaces Django's default handlers, and with them its error mail;
        # django.security (DisallowedHost) stays in the file
        'django': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        # Brings the error mail back for unhandled exceptions (HTTP 500)
        'django.request': {
            'handlers': ['console', 'file', 'mail_admins'],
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
