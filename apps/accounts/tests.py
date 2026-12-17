"""Signing up, signing in and passwords."""

import smtplib

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.test import TestCase, override_settings

User = get_user_model()

PASSWORD = "a long pass phrase"


class FailingEmailBackend(BaseEmailBackend):
    """A mail server that hangs up, as Mailgun does on a wrong password."""

    def send_messages(self, messages):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")


class SignUpTests(TestCase):
    def sign_up(self, email, username):
        return self.client.post("/accounts/signup/", {
            "email": email, "username": username, "password1": PASSWORD, "password2": PASSWORD,
        }, HTTP_HOST="localhost")

    def test_signing_up_sends_a_confirmation_email(self):
        response = self.sign_up("new@example.com", "newcomer")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("new@example.com", mail.outbox[0].to)

    @override_settings(EMAIL_BACKEND="apps.accounts.tests.FailingEmailBackend")
    def test_a_mail_server_failure_is_logged_not_a_server_error(self):
        with self.assertLogs("apps.accounts.adapter", "ERROR") as logs:
            response = self.sign_up("unlucky@example.com", "unlucky")
        self.assertEqual(response.status_code, 302)
        self.assertIn("SMTPServerDisconnected", logs.output[0])
        page = self.client.get(response["Location"], HTTP_HOST="localhost")
        self.assertContains(page, '<li class="error">There was a problem generating your verification email')

    @override_settings(EMAIL_BACKEND="apps.accounts.tests.FailingEmailBackend")
    def test_a_failed_password_reset_email_says_so_whether_or_not_the_account_exists(self):
        User.objects.create_user("forgetful", email="forgetful@example.com", password=PASSWORD)
        for email in ("forgetful@example.com", "nobody@example.com"):
            with self.assertLogs("apps.accounts.adapter", "ERROR"):
                response = self.client.post("/accounts/password/reset/", {"email": email},
                                            HTTP_HOST="localhost", follow=True)
            self.assertContains(response, '<li class="error">There was a problem generating your password reset email')

    def test_signing_up_with_a_taken_email_does_not_fail(self):
        User.objects.create_user("first", email="taken@example.com", password=PASSWORD)
        response = self.sign_up("taken@example.com", "second")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username="second").exists())

    def test_the_site_owner_username_is_reserved(self):
        self.sign_up("x@example.com", settings.SITE_OWNER_USERNAME)
        self.assertFalse(User.objects.filter(email="x@example.com").exists())


class SignInTests(TestCase):
    def sign_in(self, username):
        return self.client.post("/accounts/login/", {"login": username, "password": PASSWORD},
                                HTTP_HOST="localhost")

    def test_staff_sign_in_without_a_confirmed_email(self):
        User.objects.create_superuser("boss", email="", password=PASSWORD)
        self.assertRedirects(self.sign_in("boss"), "/", fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])

    def test_everyone_else_confirms_their_email_first(self):
        User.objects.create_user("someone", email="someone@example.com", password=PASSWORD)
        self.assertRedirects(self.sign_in("someone"), "/accounts/confirm-email/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)


class PasswordFormTests(TestCase):
    def test_a_password_that_breaks_the_rules_is_refused(self):
        user = User.objects.create_user("alice", password="old pass phrase")
        self.client.force_login(user)
        page = self.client.post("/accounts/password/change/", {
            "oldpassword": "old pass phrase", "password1": "12345678", "password2": "12345678",
        }, HTTP_HOST="localhost")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'class="errorlist')
        user.refresh_from_db()
        self.assertTrue(user.check_password("old pass phrase"))
