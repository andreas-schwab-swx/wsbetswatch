"""
Django settings auto-loader for django_wsbets project.

Automatically loads the appropriate settings module based on the
DJANGO_SETTINGS_MODULE environment variable or defaults to development.
"""

import os


# Get the environment setting
settings_module = os.environ.get('DJANGO_ENV', 'dev')

# Import the appropriate settings
if settings_module == 'prod':
    from .settings_prod import *
elif settings_module == 'dev':
    from .settings_dev import *
else:
    # Default to development settings
    from .settings_dev import *
