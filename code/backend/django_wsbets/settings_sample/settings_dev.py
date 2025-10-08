from .settings import *  # Importiere alle Basis-Einstellungen

INSTALLED_APPS.append('django_extensions')

MIDDLEWARE.append('djre.dynamic_settings_middleware.DynamicSettingsMiddleware')

# Development-specific settings
# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True
RP_ID = 'localhost'
EXPECTED_ORIGIN = 'http://localhost'

ALLOWED_HOSTS = ['localhost', 'swx01', 'swxtrader.local']

CORS_ALLOWED_ORIGINS = [
    'http://localhost',
    'http://localhost:8090',
    'https://localhost',
    'https://localhost:8090',
    'http://swx01',
    'http://swx01:8090',
    'https://swx01',
    'https://swx01:8090',
    'http://swxtrader.local',
    'https://swxtrader.local',
]

CSRF_TRUSTED_ORIGINS = [
    'http://localhost',
    'http://localhost:8090',
    'https://localhost',
    'https://localhost:8090',
    'http://swx01',
    'http://swx01:8090',
    'https://swx01',
    'https://swx01:8090',
    'http://swxtrader.local',
    'https://swxtrader.local',
]

# CSRF Cookie settings
CSRF_COOKIE_SAMESITE = 'None'  # The CSRF cookie should be sent with cross-origin requests
CSRF_COOKIE_SECURE = True  # The CSRF cookie should not be marked as secure

# Sichere Einstellungen
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
X_FRAME_OPTIONS = 'DENY'

# Email settings
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'djre-mailhog'  # Der Containername aus docker-compose.yml
EMAIL_PORT = 1025

DJOSER.update({
    "EMAIL_FRONTEND_DOMAIN": 'localhost',
    "EMAIL_FRONTEND_PROTOCOL": 'http',
    "EMAIL_FRONTEND_SITE_NAME": 'SWXTrader'
})

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.1/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = '/django/static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.1/ref/settings/#default-auto-field

MEDIA_URL = '/media/'
MEDIA_ROOT = '/django/media/'