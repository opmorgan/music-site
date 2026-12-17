import re
import smtplib
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.mail.backends.base import BaseEmailBackend
from django.test import TestCase, override_settings

from apps.songbooks.models import Collection, CollectionItem
from apps.songs.models import LyricVersion, Section, Song, Visibility

from .helpers import make_featured, make_song

User = get_user_model()


class EditorTestCase(TestCase):
    def setUp(self):
        patcher = mock.patch("apps.songs.search.rebuild_in_background")
        self.rebuild = patcher.start()
        self.addCleanup(patcher.stop)
        self.alice = User.objects.create_user("alice", password="pw")

    def get(self, url):
        return self.client.get(url, HTTP_HOST="localhost")

    def post(self, url, data, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data, HTTP_HOST="localhost", **extra)


class AddSongTests(EditorTestCase):
    def test_the_plus_is_in_the_navbar_and_asks_visitors_to_log_in(self):
        self.assertContains(self.get("/"), 'class="navbar__add" href="/songs/new/"')
        response = self.get("/songs/new/")
        self.assertRedirects(response, "/accounts/login/?next=/songs/new/", fetch_redirect_response=False)

    def test_a_new_song_is_private_and_belongs_to_its_author(self):
        make_song("send-me-the-pillow")
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/new/").status_code, 200)
        response = self.post("/songs/new/", {
            "title": "Send Me the Pillow", "visibility": "private",
            "lyrics": "[verse]\nSend me the pillow\n\n[chorus]\nThat you dream on\n\n[chorus]\n",
            "source": "", "performed_by": "", "notes": "",
        })
        song = Song.objects.get(title="Send Me the Pillow", owner=self.alice)
        self.assertEqual(song.slug, "send-me-the-pillow-2")  # the first slug was taken
        self.assertRedirects(response, "/songs/send-me-the-pillow-2/", fetch_redirect_response=False)
        self.assertEqual(song.visibility, Visibility.PRIVATE)
        self.assertEqual(song.default_version.owner, self.alice)
        self.assertEqual([(s.type, s.is_repeat) for s in song.sections],
                         [("verse", False), ("chorus", False), ("chorus", True)])
        self.rebuild.assert_called_once()

    def test_bad_lyrics_show_their_line_numbers_and_save_nothing(self):
        self.client.force_login(self.alice)
        response = self.post("/songs/new/", {
            "title": "Bad", "visibility": "private", "lyrics": "no header\n[bridge]\nx\n",
            "source": "", "performed_by": "", "notes": "",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-error-lines="2"')  # line 1 is a verse
        self.assertContains(response, "Line 2:")
        self.assertFalse(Song.objects.filter(title="Bad").exists())


class EditSongTests(EditorTestCase):
    def setUp(self):
        super().setUp()
        self.song = make_song("pillow", sections=[("verse", "Old")])  # owned by "tester"

    def edit(self, url="/songs/pillow/edit/", **data):
        return self.post(url, {"title": "Pillow", "visibility": "public", "lyrics": "[verse]\nNew\n",
                               "source": "", "performed_by": "", "notes": "", **data})

    def test_only_the_owner_can_edit(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)
        self.assertEqual(self.edit().status_code, 403)

    def test_the_owner_edits_the_title_and_lyrics(self):
        self.client.force_login(self.song.owner)
        page = self.get("/songs/pillow/edit/")
        self.assertContains(page, ">\nOld\n</textarea>")
        self.assertContains(page, "As performed by")
        self.assertRedirects(self.edit(title="Pillow Song", written_by="Carl Butler"), "/songs/pillow/",
                             fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual(self.song.title, "Pillow Song")
        self.assertEqual(self.song.written_by, "Carl Butler")
        self.assertEqual([s.text for s in self.song.sections], ["New"])

    def test_the_editor_shows_and_saves_the_users_own_collections(self):
        owner = self.song.owner
        self.client.force_login(owner)
        mine = Collection.objects.personal(owner)
        theirs = Collection.objects.personal(self.alice)
        CollectionItem.objects.create(collection=mine["review"], song=self.song)
        CollectionItem.objects.create(collection=theirs["learn"], song=self.song)

        page = self.get("/songs/pillow/edit/")
        self.assertRegex(page.content.decode(), rf'value="{mine["review"].pk}" id="id_collections_\d" checked')
        self.assertNotContains(page, f'value="{theirs["learn"].pk}"')

        def in_collections():
            return set(CollectionItem.objects.filter(song=self.song).values_list("collection", flat=True))

        self.edit(collections=[mine["learn"].pk])
        self.assertEqual(in_collections(), {mine["learn"].pk, theirs["learn"].pk})
        # Someone else's collection is refused, and nothing is saved.
        self.assertEqual(self.edit(collections=[theirs["review"].pk]).status_code, 200)
        self.assertEqual(in_collections(), {mine["learn"].pk, theirs["learn"].pk})

    def test_a_new_song_goes_in_the_collections_checked(self):
        self.client.force_login(self.alice)
        learn = Collection.objects.personal(self.alice)["learn"]
        self.post("/songs/new/", {"title": "New", "visibility": "private", "lyrics": "[verse]\nA\n",
                                  "source": "", "performed_by": "", "notes": "", "collections": [learn.pk]})
        self.assertTrue(learn.items.filter(song__title="New").exists())

    def test_a_verse_and_its_refrain_show_as_one_stanza(self):
        self.client.force_login(self.song.owner)
        self.edit(lyrics="Verse line\n[refrain]\nRefrain line\n\nNext verse\n")
        page = self.get("/songs/pillow/").content.decode()
        self.assertEqual(page.count('<div class="stanza">'), 2)
        first = page.split('<div class="stanza">')[1]
        self.assertIn("Verse line", first)
        self.assertIn('<div class="lyrics-block refrain">', first)
        self.assertNotIn("Next verse", first)

    def test_staff_edit_what_the_site_owns(self):
        site = User.objects.create_user(settings.SITE_OWNER_USERNAME)
        Song.objects.filter(pk=self.song.pk).update(owner=site)
        LyricVersion.objects.filter(pk=self.song.default_version_id).update(owner=site)
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)
        self.alice.is_staff = True
        self.alice.save()
        self.assertEqual(self.edit().status_code, 302)

    def test_superusers_edit_private_songs_but_cannot_publish_them(self):
        Song.objects.filter(pk=self.song.pk).update(visibility=Visibility.PRIVATE)
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/pillow/").status_code, 404)
        self.alice.is_superuser = True
        self.alice.save()
        self.assertContains(self.get("/songs/pillow/"), 'href="/songs/pillow/edit/"')
        self.assertContains(self.get("/songs/"), "/songs/pillow/")
        page = self.get("/songs/pillow/edit/")
        self.assertContains(page, 'class="editor__title"')
        self.assertNotContains(page, 'name="visibility"')

        response = self.edit(title="Fixed Title", written_by="Someone", visibility="public",
                             lyrics="[verse]\nFixed\n")
        self.assertRedirects(response, "/songs/pillow/", fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual((self.song.title, self.song.written_by), ("Fixed Title", "Someone"))
        self.assertEqual(self.song.visibility, Visibility.PRIVATE)
        self.assertEqual([s.text for s in self.song.sections], ["Fixed"])
        self.assertEqual(self.song.default_version.owner, self.song.owner)

    def test_superusers_can_make_public_songs_private(self):
        self.alice.is_superuser = True
        self.alice.save()
        self.client.force_login(self.alice)
        self.assertContains(self.get("/songs/pillow/edit/"), 'name="visibility"')
        self.assertEqual(self.edit(visibility="private").status_code, 302)
        self.song.refresh_from_db()
        self.assertEqual(self.song.visibility, Visibility.PRIVATE)

    def test_a_version_owner_edits_their_version_but_not_the_song(self):
        version = LyricVersion.objects.create(song=self.song, owner=self.alice, label="mine")
        Section.objects.create(version=version, order=0, type="verse", text="Mine")
        self.client.force_login(self.alice)
        url = f"/songs/pillow/versions/{version.pk}/"
        self.assertContains(self.get(url), "Mine")
        page = self.get(url + "edit/")
        self.assertNotContains(page, 'class="editor__title"')
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)  # the default version

        response = self.edit(url + "edit/", title="Hijacked", lyrics="[verse]\nChanged\n")
        self.assertRedirects(response, url, fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual(self.song.title, "Pillow")
        self.assertEqual([s.text for s in version.sections.all()], ["Changed"])
        self.assertEqual([s.text for s in self.song.sections], ["Old"])


class DeleteSongTests(EditorTestCase):
    def setUp(self):
        super().setUp()
        self.song = make_song("pillow")
        Song.objects.filter(pk=self.song.pk).update(owner=self.alice)
        LyricVersion.objects.filter(song=self.song).update(owner=self.alice)
        self.song.refresh_from_db()
        Collection.objects.personal(self.alice)["learn"].songs.add(self.song)

    def add_version(self, owner, label="other"):
        version = LyricVersion.objects.create(song=self.song, owner=owner, label=label)
        Section.objects.create(version=version, order=0, type="verse", text=label)
        return version

    def test_deleting_the_only_version_deletes_the_song(self):
        self.client.force_login(self.alice)
        self.assertContains(self.get("/songs/pillow/edit/"), '<a class="editor__delete" href="/songs/pillow/delete/">Delete</a>')
        page = self.get("/songs/pillow/delete/")
        self.assertContains(page, "Are you sure you want to delete this chart?")
        self.assertContains(page, '<a href="/songs/pillow/edit/">Cancel</a>')
        self.assertTrue(Song.objects.filter(slug="pillow").exists())  # asking deletes nothing
        response = self.post("/songs/pillow/delete/", {})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertFalse(Song.objects.filter(slug="pillow").exists())
        self.assertFalse(CollectionItem.objects.filter(song_id=self.song.pk).exists())
        self.rebuild.assert_called_once()  # search forgets it

    def test_deleting_another_version_keeps_the_song_and_its_default(self):
        other = self.add_version(self.alice)
        self.client.force_login(self.alice)
        url = f"/songs/pillow/versions/{other.pk}/"
        self.assertContains(self.get(url + "edit/"), f'href="{url}delete/">Delete</a>')
        response = self.post(url + "delete/", {})
        self.assertRedirects(response, "/songs/pillow/", fetch_redirect_response=False)
        self.assertFalse(LyricVersion.objects.filter(pk=other.pk).exists())
        self.song.refresh_from_db()
        self.assertEqual(self.song.default_version.label, "")

    def test_deleting_the_default_version_makes_another_the_default(self):
        default = self.song.default_version
        other = self.add_version(self.alice)
        self.client.force_login(self.alice)
        self.post("/songs/pillow/delete/", {})
        self.assertFalse(LyricVersion.objects.filter(pk=default.pk).exists())
        self.song.refresh_from_db()
        self.assertEqual(self.song.default_version, other)
        self.assertContains(self.get("/songs/pillow/"), "other")
        self.assertTrue(CollectionItem.objects.filter(song=self.song).exists())  # still in learn

    def test_a_version_owner_deletes_their_version_but_not_others(self):
        bob = User.objects.create_user("bob")
        theirs = self.add_version(bob, "bobs")
        self.client.force_login(bob)
        self.assertEqual(self.post("/songs/pillow/delete/", {}).status_code, 403)  # alice's
        self.post(f"/songs/pillow/versions/{theirs.pk}/delete/", {})
        self.assertFalse(LyricVersion.objects.filter(pk=theirs.pk).exists())
        self.assertTrue(Song.objects.filter(slug="pillow").exists())

    def test_no_one_else_deletes_it(self):
        bob = User.objects.create_user("bob")
        self.assertRedirects(self.post("/songs/pillow/delete/", {}),
                             "/accounts/login/?next=/songs/pillow/delete/", fetch_redirect_response=False)
        self.client.force_login(bob)
        self.assertEqual(self.post("/songs/pillow/delete/", {}).status_code, 403)
        bob.is_superuser = True  # superusers edit others' words, but don't delete them
        bob.save()
        self.assertNotContains(self.get("/songs/pillow/edit/"), "editor__delete")
        self.assertEqual(self.post("/songs/pillow/delete/", {}).status_code, 403)
        self.assertTrue(Song.objects.filter(slug="pillow").exists())

    def test_new_songs_have_no_delete(self):
        self.client.force_login(self.alice)
        self.assertNotContains(self.get("/songs/new/"), "editor__delete")


class SongPageTests(EditorTestCase):
    def test_visitors_see_what_is_known_about_the_song_but_no_edit_link(self):
        song = make_song("pillow")
        Song.objects.filter(pk=song.pk).update(written_by="Carl Butler")
        page = self.get("/songs/pillow/")
        self.assertContains(page, '<summary class="section-break">')
        self.assertContains(page, "<dt>written by</dt> <dd>Carl Butler</dd>")
        self.assertContains(page, "<dt>last modified</dt>")
        self.assertNotContains(page, "as performed by")  # blank, so left out
        self.assertNotContains(page, ">edit</a>")
        self.assertNotContains(page, "song-collections")

    def test_last_modified_says_who_saved_the_song_last(self):
        song = make_song("pillow", sections=[("verse", "Old")])  # owned by "tester"
        self.client.force_login(song.owner)
        self.post("/songs/pillow/edit/", {"title": "Pillow", "visibility": "public", "lyrics": "[verse]\nNew\n",
                                          "source": "", "performed_by": "", "notes": ""})
        page = self.get("/songs/pillow/")
        self.assertRegex(page.content.decode(),
                         r'<dt>last modified by</dt> <dd>tester <span class="song-info__label">on</span> \w+ \d+, \d{4}</dd>')

    def test_contributed_by_is_added_by_or_else_the_owner(self):
        song = make_song("pillow")  # owned by "tester"
        self.assertContains(self.get("/songs/pillow/"), "<dt>contributed by</dt> <dd>tester</dd>")
        LyricVersion.objects.filter(pk=song.default_version_id).update(added_by="Owen", performed_by="Kitty Wells")
        page = self.get("/songs/pillow/")
        self.assertContains(page, "<dt>contributed by</dt> <dd>Owen</dd>")
        self.assertContains(page, "<dt>as performed by</dt> <dd>Kitty Wells</dd>")

    def test_private_songs_show_their_owner_in_lists(self):
        song = make_song("secret", visibility=Visibility.PRIVATE)
        self.client.force_login(song.owner)
        self.assertContains(self.get("/songs/"), '<span class="private-mark">(tester)</span>')

    def test_the_owner_sees_an_edit_link_in_the_closed_menu(self):
        song = make_song("pillow")
        self.client.force_login(song.owner)
        page = self.get("/songs/pillow/")
        self.assertContains(page, '<details class="song-more">')
        self.assertContains(page, 'href="/songs/pillow/edit/"')

    def test_private_songs_are_seen_only_by_their_owner(self):
        song = make_song("secret", visibility=Visibility.PRIVATE)
        self.assertEqual(self.get("/songs/secret/").status_code, 404)
        self.assertNotContains(self.get("/songs/"), "/songs/secret/")
        self.client.force_login(song.owner)
        self.assertEqual(self.get("/songs/secret/").status_code, 200)
        self.assertContains(self.get("/songs/"), "/songs/secret/")


class DisplayTitleTests(EditorTestCase):
    def test_a_title_no_other_song_has_shows_alone(self):
        make_song("pillow", "Pillow")
        self.assertContains(self.get("/songs/"), ">Pillow<")

    def test_songs_sharing_a_title_show_whose_version_they_are(self):
        make_song("wayfaring", "Wayfaring Stranger")
        theirs = make_song("wayfaring-2", "wayfaring stranger", visibility=Visibility.PRIVATE)
        theirs.owner = theirs.default_version.owner = self.alice
        theirs.default_version.label = "Tony Rice"
        theirs.save()
        theirs.default_version.save()

        # Only songs the viewer can see count: visitors can't see alice's.
        page = self.get("/songs/")
        self.assertContains(page, ">Wayfaring Stranger<")
        self.assertContains(self.get("/songs/wayfaring/"), 'data-search-title="Wayfaring Stranger">')

        self.client.force_login(self.alice)
        page = self.get("/songs/")
        self.assertContains(page, ">Wayfaring Stranger | Version (tester)<")
        self.assertContains(page, ">wayfaring stranger | Version (alice): Tony Rice ")
        # The page keeps the plain title; search results get the long one.
        page = self.get("/songs/wayfaring/")
        self.assertContains(page, 'data-search-title="Wayfaring Stranger | Version (tester)">Wayfaring Stranger</h1>')


class CollectionCheckboxTests(EditorTestCase):
    def test_users_put_songs_in_their_own_lists(self):
        song = make_song("pillow")
        self.client.force_login(self.alice)
        page = self.get("/songs/pillow/")  # makes alice's lists
        mine = Collection.objects.personal(self.alice)
        learn, review = mine["learn"], mine["review"]
        self.assertContains(page, f'value="{learn.pk}"')

        response = self.post("/songs/pillow/collections/", {"collection": [learn.pk, review.pk]},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(set(CollectionItem.objects.filter(song=song).values_list("collection", flat=True)),
                         {learn.pk, review.pk})

        self.post("/songs/pillow/collections/", {"collection": [learn.pk]})
        self.assertEqual(list(CollectionItem.objects.filter(song=song).values_list("collection", flat=True)),
                         [learn.pk])

    def test_only_superusers_change_the_featured_songs(self):
        make_song("pillow")
        featured = make_featured()
        self.client.force_login(self.alice)
        self.assertNotContains(self.get("/songs/pillow/"), f'value="{featured.pk}"')
        self.post("/songs/pillow/collections/", {"collection": [featured.pk]})
        self.assertFalse(featured.items.exists())

        self.alice.is_staff = True
        self.alice.save()
        self.assertNotContains(self.get("/songs/pillow/"), f'value="{featured.pk}"')
        self.alice.is_superuser = True
        self.alice.save()
        self.assertContains(self.get("/songs/pillow/"), f'value="{featured.pk}"')
        self.post("/songs/pillow/collections/", {"collection": [featured.pk]})
        self.assertTrue(featured.items.exists())

    def test_even_the_site_account_changes_featured_only_as_a_superuser(self):
        featured = make_featured()
        self.assertNotIn(featured, Collection.objects.editable_by(featured.owner))

    def test_only_public_songs_are_featured(self):
        make_song("secret", visibility=Visibility.PRIVATE)
        featured = make_featured()
        self.alice.is_superuser = True
        self.alice.save()
        self.client.force_login(self.alice)
        self.assertNotContains(self.get("/songs/secret/"), f'value="{featured.pk}"')
        self.post("/songs/secret/collections/", {"collection": [featured.pk]})
        self.assertFalse(featured.items.exists())

        # Alice can't make tester's song public, so it can't be featured.
        self.assertNotContains(self.get("/songs/secret/edit/"), f'value="{featured.pk}"')
        self.post("/songs/secret/edit/", {"lyrics": "[verse]\nA\n", "source": "", "performed_by": "",
                                          "notes": "", "collections": [featured.pk]})
        self.assertFalse(featured.items.exists())

    def test_the_editor_shows_featured_only_while_public_is_chosen(self):
        owner = make_song("mine", visibility=Visibility.PRIVATE).owner
        featured = make_featured()
        owner.is_superuser = True
        owner.save()
        self.client.force_login(owner)
        self.assertContains(self.get("/songs/mine/edit/"), '<label class="editor__featured" hidden>')

        response = self.post("/songs/mine/edit/", {"title": "Mine", "visibility": "private", "lyrics": "[verse]\nA\n",
                                                   "source": "", "performed_by": "", "notes": "",
                                                   "collections": [featured.pk]})
        self.assertContains(response, "Only Public charts can be featured")
        self.assertFalse(featured.items.exists())

        self.post("/songs/mine/edit/", {"title": "Mine", "visibility": "public", "lyrics": "[verse]\nA\n",
                                        "source": "", "performed_by": "", "notes": "", "collections": [featured.pk]})
        self.assertTrue(featured.items.exists())
        self.assertContains(self.get("/songs/mine/edit/"), '<label class="editor__featured"><input')

    def test_a_featured_song_made_private_leaves_featured(self):
        song = make_song("pillow")
        featured = make_featured([song])
        self.client.force_login(song.owner)
        self.post("/songs/pillow/edit/", {"title": "Pillow", "visibility": "private", "lyrics": "[verse]\nA\n",
                                          "source": "", "performed_by": "", "notes": ""})
        song.refresh_from_db()
        self.assertEqual(song.visibility, Visibility.PRIVATE)
        self.assertFalse(featured.items.exists())


class FailingEmailBackend(BaseEmailBackend):
    """A mail server that hangs up, as Mailgun does on a wrong password."""

    def send_messages(self, messages):
        raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")


class SignUpTests(TestCase):
    def test_signing_up_sends_a_confirmation_email(self):
        response = self.client.post("/accounts/signup/", {
            "email": "new@example.com", "username": "newcomer",
            "password1": "a long pass phrase", "password2": "a long pass phrase",
        }, HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("new@example.com", mail.outbox[0].to)

    @override_settings(EMAIL_BACKEND="apps.songs.tests.test_editor.FailingEmailBackend")
    def test_a_mail_server_failure_is_logged_not_a_server_error(self):
        with self.assertLogs("apps.accounts.adapter", "ERROR") as logs:
            response = self.client.post("/accounts/signup/", {
                "email": "unlucky@example.com", "username": "unlucky",
                "password1": "a long pass phrase", "password2": "a long pass phrase",
            }, HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 302)
        self.assertIn("SMTPServerDisconnected", logs.output[0])
        page = self.client.get(response["Location"], HTTP_HOST="localhost")
        self.assertContains(page, '<li class="error">There was a problem generating your verification email')

    @override_settings(EMAIL_BACKEND="apps.songs.tests.test_editor.FailingEmailBackend")
    def test_a_failed_password_reset_email_says_so_whether_or_not_the_account_exists(self):
        User.objects.create_user("forgetful", email="forgetful@example.com", password="a long pass phrase")
        for email in ("forgetful@example.com", "nobody@example.com"):
            with self.assertLogs("apps.accounts.adapter", "ERROR"):
                response = self.client.post("/accounts/password/reset/", {"email": email},
                                            HTTP_HOST="localhost", follow=True)
            self.assertContains(response, '<li class="error">There was a problem generating your password reset email')

    def test_signing_up_with_a_taken_email_does_not_fail(self):
        User.objects.create_user("first", email="taken@example.com", password="a long pass phrase")
        response = self.client.post("/accounts/signup/", {
            "email": "taken@example.com", "username": "second",
            "password1": "a long pass phrase", "password2": "a long pass phrase",
        }, HTTP_HOST="localhost")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username="second").exists())

    def test_the_site_owner_username_is_reserved(self):
        self.client.post("/accounts/signup/", {
            "email": "x@example.com", "username": settings.SITE_OWNER_USERNAME,
            "password1": "a long pass phrase", "password2": "a long pass phrase",
        }, HTTP_HOST="localhost")
        self.assertFalse(User.objects.filter(email="x@example.com").exists())


class SignInTests(TestCase):
    def sign_in(self, username):
        return self.client.post("/accounts/login/", {"login": username, "password": "a long pass phrase"},
                                HTTP_HOST="localhost")

    def test_staff_sign_in_without_a_confirmed_email(self):
        User.objects.create_superuser("boss", email="", password="a long pass phrase")
        self.assertRedirects(self.sign_in("boss"), "/", fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])

    def test_everyone_else_confirms_their_email_first(self):
        User.objects.create_user("someone", email="someone@example.com", password="a long pass phrase")
        self.assertRedirects(self.sign_in("someone"), "/accounts/confirm-email/", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)


class PasswordFormTests(TestCase):
    def test_the_change_password_page_is_a_card_with_the_rules(self):
        user = User.objects.create_user("alice", password="pw")
        self.client.force_login(user)
        page = self.client.get("/accounts/password/change/", HTTP_HOST="localhost")
        html = page.content.decode()
        inputs = re.findall(r'<input type="password"[^>]*>', html)
        self.assertEqual(len(inputs), 3)
        for tag in inputs:
            self.assertNotIn("placeholder", tag)
        self.assertContains(page, '<form class="password-card"')
        self.assertContains(page, 'data-check="length" data-min-length="8"')
        self.assertContains(page, 'data-check="numeric"')
        self.assertContains(page, 'href="/accounts/password/reset/"')  # "Forgot your password?"
        self.assertContains(page, 'src="/static/js/password.js"')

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

