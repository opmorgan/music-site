"""Signing up, signing in and passwords."""

import re
import smtplib
import tempfile
from pathlib import Path
from unittest import mock

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.forms import model_to_dict
from django.test import TestCase, override_settings

from apps.songbooks.models import Collection, Share
from apps.songs.models import LyricVersion, Song
from apps.songs.tests.helpers import make_song, own_collections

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


class ManageEmailTests(TestCase):
    def test_adding_an_address_and_making_it_the_primary_one(self):
        user = User.objects.create_user("alice", email="first@example.com")
        EmailAddress.objects.create(user=user, email="first@example.com", verified=True, primary=True)
        self.client.force_login(user)

        def post(**data):
            return self.client.post("/accounts/email/", data, HTTP_HOST="localhost", follow=True)

        page = self.client.get("/accounts/email/", HTTP_HOST="localhost")
        self.assertContains(page, "first@example.com")
        for button in ("action_primary", "action_send", "action_remove"):
            self.assertNotContains(page, button)  # nothing to do with only one

        page = post(action_add="", email="second@example.com")
        self.assertContains(page, 'value="first@example.com" checked data-primary')
        # main.css shows the button to re-send only while such an address is selected.
        self.assertContains(page, 'value="second@example.com" data-unverified')
        self.assertContains(page, "data-unverified", count=1)
        self.assertContains(page, "action_send")
        self.assertEqual(mail.outbox[-1].to, ["second@example.com"])

        EmailAddress.objects.filter(email="second@example.com").update(verified=True)
        page = post(action_primary="", email="second@example.com")
        self.assertContains(page, "action_remove")
        self.assertNotContains(page, "data-unverified")
        page = post(action_remove="", email="first@example.com")
        self.assertNotContains(page, 'value="first@example.com"')
        user.refresh_from_db()
        self.assertEqual(user.email, "second@example.com")


class PasswordFormTests(TestCase):
    def test_the_rules_for_a_new_password_are_listed(self):
        self.client.force_login(User.objects.create_user("alice", password="old pass phrase"))
        page = self.client.get("/accounts/password/change/", HTTP_HOST="localhost").content.decode()
        self.assertEqual(re.findall(r'data-check="(\w+)"', page), ["length", "numeric", "match"])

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


class UserAdminTests(TestCase):
    def save_user(self, user, **changes):
        """Submit user's page in the admin."""
        data = {k: v for k, v in model_to_dict(user).items() if v not in (None, False)}
        data.update(date_joined_0="2026-12-04", date_joined_1="12:00:00", **changes)
        with mock.patch("apps.songs.search.rebuild_in_background") as rebuild, \
                self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/admin/accounts/user/{user.pk}/change/", data, HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 302)
        return rebuild

    def test_a_former_superuser_loses_their_private_search_index(self):
        self.client.force_login(User.objects.create_superuser("admin"))
        boss = User.objects.create_superuser("boss", password=PASSWORD)
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_PRIVATE_DIR=Path(tmp)):
            index = Path(tmp, str(boss.pk))
            index.mkdir()
            self.save_user(boss, first_name="Bo").assert_not_called()
            self.assertTrue(index.exists())  # nothing they may see has changed
            self.save_user(boss, is_superuser="").assert_called_once_with({boss.pk})
            self.assertFalse(index.exists())
        boss.refresh_from_db()
        self.assertFalse(boss.is_superuser)


class DeleteAccountTests(TestCase):
    def setUp(self):
        patcher = mock.patch("apps.songs.search.rebuild_in_background")
        self.rebuild = patcher.start()
        self.addCleanup(patcher.stop)
        self.alice = User.objects.create_user("alice", password=PASSWORD)
        self.bob = User.objects.create_user("bob")
        self.mine = make_song("mine")
        Song.objects.filter(pk=self.mine.pk).update(owner=self.alice)
        LyricVersion.objects.filter(song=self.mine).update(owner=self.alice)
        # A song of bob's, with a version of alice's, which is its default.
        self.theirs = make_song("theirs")
        Song.objects.filter(pk=self.theirs.pk).update(owner=self.bob)
        LyricVersion.objects.filter(song=self.theirs).update(owner=self.bob)
        hers = LyricVersion.objects.create(song=self.theirs, owner=self.alice)
        Song.objects.filter(pk=self.theirs.pk).update(default_version=hers)
        own_collections(self.bob)["learn"].songs.add(self.mine)
        Share.objects.create(user=self.alice, collection=own_collections(self.bob)["review"])
        self.client.force_login(self.alice)

    def delete(self, phrase, password=PASSWORD):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/accounts/delete/", {"phrase": phrase, "password": password},
                                    HTTP_HOST="localhost")

    def test_the_account_page_links_to_it(self):
        self.assertContains(self.client.get("/accounts/", HTTP_HOST="localhost"), 'href="/accounts/delete/"')

    def test_only_the_exact_phrase_deletes(self):
        page = self.client.get("/accounts/delete/", HTTP_HOST="localhost")
        self.assertContains(page, 'data-phrase="DELETE ACCOUNT"')
        for phrase in ("", "delete account", "DELETE"):
            self.assertEqual(self.delete(phrase).status_code, 200)
        self.assertTrue(User.objects.filter(username="alice").exists())

    def test_only_with_the_right_password(self):
        self.assertContains(self.client.get("/accounts/delete/", HTTP_HOST="localhost"),
                            'autocomplete="current-password"')
        for password in ("", "wrong", PASSWORD.upper()):
            self.assertEqual(self.delete("DELETE ACCOUNT", password).status_code, 200)
        self.assertTrue(User.objects.filter(username="alice").exists())

    def test_deleting_takes_everything_of_theirs_and_signs_them_out(self):
        self.assertRedirects(self.delete(" DELETE ACCOUNT "), "/", fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(username="alice").exists())
        self.assertFalse(Song.objects.filter(slug="mine").exists())
        self.assertFalse(Collection.objects.filter(owner__username="alice").exists())
        self.assertFalse(Share.objects.exists())
        self.assertFalse(LyricVersion.objects.filter(song__owner=self.bob).exclude(owner=self.bob).exists())
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.default_version.owner, self.bob)  # bob's own, now
        self.assertFalse(self.bob.collections.get(slug="learn").items.exists())
        self.rebuild.assert_called_once_with(None)  # every search index
        self.assertEqual(self.client.get("/accounts/", HTTP_HOST="localhost").status_code, 302)  # signed out

    def test_visitors_are_asked_to_sign_in(self):
        self.client.logout()
        self.assertEqual(self.client.post("/accounts/delete/", {"phrase": "DELETE ACCOUNT"},
                                          HTTP_HOST="localhost").status_code, 302)
        self.assertTrue(User.objects.filter(username="alice").exists())

    def assert_alice_is_gone(self):
        self.assertFalse(User.objects.filter(username="alice").exists())
        self.assertFalse(Song.objects.filter(slug="mine").exists())
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.default_version.owner, self.bob)

    def test_the_admin_deletes_users_the_same_way(self):
        admin = User.objects.create_superuser("admin", password=PASSWORD)
        self.client.force_login(admin)
        url = f"/admin/accounts/user/{self.alice.pk}/delete/"
        page = self.client.get(url, HTTP_HOST="localhost")
        self.assertNotContains(page, "protected")
        self.assertContains(page, "Songs: 1")  # hers, as what goes
        self.assertContains(page, "Lyric versions: 2")  # its, and hers of bob's song
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {"post": "yes"}, HTTP_HOST="localhost")
        self.assert_alice_is_gone()
        self.rebuild.assert_called_once_with(None)

    def test_the_admin_deletes_several_users_with_one_rebuild(self):
        admin = User.objects.create_superuser("admin", password=PASSWORD)
        self.client.force_login(admin)
        carol = User.objects.create_user("carol")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post("/admin/accounts/user/", {
                "action": "delete_selected", "post": "yes",
                "_selected_action": [self.alice.pk, carol.pk]}, HTTP_HOST="localhost")
        self.assert_alice_is_gone()
        self.assertFalse(User.objects.filter(username="carol").exists())
        self.rebuild.assert_called_once_with(None)
