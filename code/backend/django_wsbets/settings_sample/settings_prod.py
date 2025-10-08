from .settings import *  # Importiere alle Basis-Einstellungen
from dotenv import load_dotenv
import os


# Development-specific settings
# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False
RP_ID = 'www.swxtrader.biz'
EXPECTED_ORIGIN = 'https://www.swxtrader.biz'

ALLOWED_HOSTS = ['www.swxtrader.biz', 'swxtrader.biz']

CORS_ALLOWED_ORIGINS = [
    'https://www.swxtrader.biz',  # The production frontend
]

CSRF_TRUSTED_ORIGINS = [
    'https://www.swxtrader.biz',  # The production frontend
]

# CSRF Cookie settings
CSRF_COOKIE_SAMESITE = 'None'  # The CSRF cookie should be sent with cross-origin requests
CSRF_COOKIE_SECURE = True  # The CSRF cookie should not be marked as secure

# Sichere Einstellungen
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
X_FRAME_OPTIONS = 'DENY'

# Email settings
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'eagle.swxtrader.biz'  # oder der tatsächliche SMTP-Server in Produktion
EMAIL_PORT = 587  # Beispiel für TLS; kann sich je nach SMTP-Setup unterscheiden
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD')

DJOSER.update({
    "EMAIL_FRONTEND_DOMAIN": 'www.swxtrader.biz',
    "EMAIL_FRONTEND_PROTOCOL": 'https',
    "EMAIL_FRONTEND_SITE_NAME": 'SWXTrader'
})

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.1/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = '/var/www/clients/client0/web1/django/static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.1/ref/settings/#default-auto-field

MEDIA_URL = '/media/'
MEDIA_ROOT = '/var/www/clients/client0/web1/django/media/'
