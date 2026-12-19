"""
Django settings package for the wsbetswatch_django project.

Settings are split into:
- settings.py: Common settings for all environments
- settings_dev.py: Development-specific settings
- settings_prod.py: Production-specific settings

Set the DJANGO_SETTINGS_MODULE environment variable to select:
- wsbetswatch_django.settings.settings_dev (development)
- wsbetswatch_django.settings.settings_prod (production)

All configuration comes from environment variables: in dev compose passes
them from docker/.env, in production systemd and the deploy scripts read
~/wsbetswatch_app/.env. No settings module reads a .env file itself.
"""
