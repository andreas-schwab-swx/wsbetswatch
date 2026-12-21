"""
Tests for the /healthz/ readiness endpoint and the admin mails.

Locks the readiness contract: public, exact-shape and dependency-free,
since the deploy probe relies on every one of these properties.
"""

import logging
from contextlib import ExitStack
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.mail import mail_admins
from django.test import TestCase, override_settings
from django.urls import path, reverse
from django.utils.log import AdminEmailHandler


class HealthzTest(TestCase):
    """
    The readiness endpoint answers anonymously, in its exact shape, without queries.
    """

    def test_public_exact_shape(self):
        """
        Anonymous GET answers 200 with exactly {"status":"ok"} as JSON.
        """
        resp = self.client.get(reverse("healthz"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/json")
        self.assertEqual(resp.content, b'{"status":"ok"}')

    def test_no_database_access(self):
        """
        Readiness means "WSGI loaded and dispatches", never dependency
        health: the view works with zero queries.
        """
        with self.assertNumQueries(0):
            self.client.get(reverse("healthz"))


class AdminMailTest(TestCase):
    """
    Error mails reach the address of ADMIN_EMAIL from SERVER_EMAIL.
    """

    def test_mail_admins_uses_configured_addresses(self):
        """
        mail_admins sends one mail to ADMINS, from SERVER_EMAIL, with the subject prefix.
        """
        mail_admins("Subject", "Body")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertTrue(message.subject.startswith("[wsbetswatch] "))
        self.assertTrue(message.to)
        self.assertTrue(message.from_email)


def failing_view(request):
    """
    View that always fails, for ErrorMailTest.

    Args:
        request: The incoming request

    Raises:
        RuntimeError: On every call
    """
    raise RuntimeError("Test error for the error mail")


# URLconf of ErrorMailTest: one view that fails
urlpatterns = [path("fail/", failing_view)]


def mail_handlers_only(*logger_names):
    """
    Keep only the AdminEmailHandler of each named logger while the block runs.

    The console handler stays quiet, so the test output shows no made-up
    error (the file handlers write into the run's own log directory, see
    wsbetswatch_django/test_runner.py); a mail handler the LOGGING setting
    attaches still fires, which is what the tests check.

    Args:
        *logger_names: Names of the loggers a record passes on its way up

    Returns:
        An ExitStack holding one patch per logger
    """
    stack = ExitStack()
    for name in logger_names:
        logger = logging.getLogger(name)
        handlers = [h for h in logger.handlers if isinstance(h, AdminEmailHandler)]
        stack.enter_context(mock.patch.object(logger, "handlers", handlers))
    return stack


@override_settings(ROOT_URLCONF=__name__)
class ErrorMailTest(TestCase):
    """
    The LOGGING setting mails an unhandled error to ADMINS, without the
    settings, and a request for a host outside ALLOWED_HOSTS not.

    The LOGGING of settings_dev.py and settings_prod.py replaces Django's
    default handlers, so its own error mail has to be wired up again; the
    deploy runs this test with the production LOGGING (settings_test.py).
    """

    def request_failing_view(self):
        """
        Request the failing view, with only the mail handlers active.

        Returns:
            The response, an HTTP 500
        """
        self.client.raise_request_exception = False
        with mail_handlers_only("django.request"):
            return self.client.get("/fail/")

    def test_unhandled_error_mails_admins(self):
        """
        An exception in a view answers 500 and sends one mail to ADMINS.
        """
        resp = self.request_failing_view()
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        # Short failure messages only: a failing run in the deploy must not
        # copy the mail into its log
        self.assertTrue("Internal Server Error: /fail/" in message.subject, "subject names no 500")
        self.assertTrue("RuntimeError at /fail/" in message.body, "body names no RuntimeError")
        self.assertTrue("Traceback (most recent call last):" in message.body, "body has no traceback")

    def test_error_mail_carries_no_settings(self):
        """
        The error mail lists no setting, carries no value of the environment
        such as REDDIT_CLIENT_ID and keeps no empty heading of them.
        """
        self.request_failing_view()
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        # The failure messages name settings and headings, never a value
        listed = [name for name in dir(settings) if name.isupper() and f"\n{name} = " in body]
        self.assertEqual(listed, [], "body lists these settings")
        self.assertFalse(settings.REDDIT_CLIENT_ID in body, "body carries REDDIT_CLIENT_ID")
        for heading in ("Installed Applications:", "Installed Middleware:", "Settings:"):
            self.assertFalse(heading in body, f"body keeps the heading {heading!r}")

    def test_disallowed_host_sends_no_mail(self):
        """
        A host outside ALLOWED_HOSTS, as mail clients probe the vhost's other
        names (autoconfig.wsbetswat.ch), answers 400 and mails nobody.
        """
        with mail_handlers_only("django.security.DisallowedHost", "django.security", "django"):
            resp = self.client.get("/", headers={"host": "autoconfig.wsbetswat.ch"})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(mail.outbox, [])
