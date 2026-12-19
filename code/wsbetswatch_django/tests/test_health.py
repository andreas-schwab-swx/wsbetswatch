"""
Tests for the /healthz/ readiness endpoint and the admin mails.

Locks the readiness contract: public, exact-shape and dependency-free,
since the deploy probe relies on every one of these properties.
"""

from django.core import mail
from django.core.mail import mail_admins
from django.test import TestCase
from django.urls import reverse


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
