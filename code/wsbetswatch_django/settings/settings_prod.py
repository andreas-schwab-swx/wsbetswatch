"""
Production settings for wsbetswatch_django project.

These settings are optimized for production deployment.
"""

from .settings import *


# Required environment variables check for production
# Throws error if any required vars are missing
REQUIRED_ENV_VARS = [
    'STATIC_ROOT',
    'MEDIA_ROOT',
    'EMAIL_HOST',
    'EMAIL_PORT',
    'EMAIL_USE_TLS',
    'EMAIL_HOST_USER',
    'EMAIL_HOST_PASSWORD',
]
check_required_env_vars(REQUIRED_ENV_VARS)





# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False


ALLOWED_HOSTS = [
    'wsbetswat.ch',
    'www.wsbetswat.ch',
]





# CORS settings for production
CORS_ALLOWED_ORIGINS = [
    'https://wsbetswat.ch',
    'https://www.wsbetswat.ch',
]








# CSRF Trusted Origins
CSRF_TRUSTED_ORIGINS = [
    'https://wsbetswat.ch',
    'https://www.wsbetswat.ch',
]








# CSRF Cookie settings for production
CSRF_COOKIE_SAMESITE = 'Strict'
CSRF_COOKIE_SECURE = True

# Security settings for production
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
X_FRAME_OPTIONS = 'DENY'
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True

# Email through an authenticated SMTP host
MAILERS = {
    'default': {
        'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'OPTIONS': {
            'host': env('EMAIL_HOST'),
            'port': env.int('EMAIL_PORT'),
            'username': env('EMAIL_HOST_USER'),
            'password': env('EMAIL_HOST_PASSWORD'),
            'use_tls': env.bool('EMAIL_USE_TLS'),
            'use_ssl': False,
            'timeout': 10,
        },
    },
}

# Static files configuration
STATIC_ROOT = env('STATIC_ROOT')

# Media files configuration
MEDIA_URL = '/media/'
MEDIA_ROOT = env('MEDIA_ROOT')

# Logging configuration for production (LOG_DIR from settings.py)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{message}',
            'style': '{',
        },
        # Log file entries need timestamps, console output goes to journald which adds its own
        'timestamped': {
            'format': '{asctime} {levelname:<8} {name}: {message}',
            'datefmt': '%Y-%m-%d %H:%M:%S',
            'style': '{',
        },
    },




    'handlers': {
        # Only logrotate rotates (docker/config/logrotate/wsbetswatch_app);
        # WatchedFileHandler reopens the file it moved
        'file': {
            'level': 'INFO',
            'class': 'logging.handlers.WatchedFileHandler',
            'delay': True,
            'filename': f'{LOG_DIR}/wsbetswatch.log',
            'formatter': 'timestamped',
        },
        'console': {
            'level': 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['file', 'console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'reddit': {
            'handlers': ['file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'stocks': {
            'handlers': ['file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
        'analysis': {
            'handlers': ['file', 'console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
