"""
Test settings for wsbetswatch_django project.

The production settings for the Django suite on production
(``docker/scripts/prod/run-django-tests.sh``), as in swxtrader. Inheriting
prod keeps the run realistic (database, mail, security headers); the
override only removes what breaks the in-process test client.
"""

from .settings_prod import *


# SECURE_SSL_REDIRECT 301-redirects every plain-HTTP request. The Django
# test client speaks HTTP, so every ``self.client.get(...)`` would assert
# against a 301 instead of the real response.
SECURE_SSL_REDIRECT = False
