from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.songs.models import LyricVersion, Song, Visibility
from apps.songs.tests.helpers import make_song, own_collections

from .models import Collection, CollectionItem, Share, song_audience

User = get_user_model()


class SharingTestCase(TestCase):
    def setUp(self):
        patcher = mock.patch("apps.songs.search.rebuild_in_background")
        self.rebuild = patcher.start()
        self.addCleanup(patcher.stop)
        self.alice = User.objects.create_user("alice")
        self.bob = User.objects.create_user("bob")
        self.carol = User.objects.create_user("carol")
        self.client.defaults["HTTP_HOST"] = "localhost"
        self.song = make_song("secret", "Secret Song", visibility=Visibility.PRIVATE)
        Song.objects.filter(pk=self.song.pk).update(owner=self.alice)
        LyricVersion.objects.filter(song=self.song).update(owner=self.alice)
        self.song.refresh_from_db()
        self.collection = own_collections(self.alice)["learn"]

    def post(self, url, data, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data, **extra)

    def invite(self, url, username="bob", role="view", **extra):
        self.client.force_login(self.alice)
        return self.post(url, {"invite": 1, "username": username, "role": role, **extra})

    def accept(self, user):
        self.client.force_login(user)
        share = user.shares.get()
        return self.post("/accounts/invitations/", {"share": share.pk, "accept": 1})

    def visible(self, user):
        return set(Song.objects.visible_to(user).values_list("slug", flat=True))


class SongSharingTests(SharingTestCase):
    def test_a_shared_song_is_seen_once_the_invitation_is_accepted(self):
        url = "/songs/secret/sharing/"
        self.assertRedirects(self.invite(url), url)
        self.assertNotIn("secret", self.visible(self.bob))  # invited, not yet accepted
        self.client.force_login(self.bob)
        self.assertContains(self.client.get("/"), 'Invitations <span class="invitation-count">(1)</span>')
        page = self.client.get("/accounts/invitations/")
        self.assertContains(page, "Secret Song")
        self.assertContains(page, "(alice)")

        self.assertRedirects(self.accept(self.bob), "/songs/secret/")
        self.assertIn("secret", self.visible(self.bob))
        self.assertNotContains(self.client.get("/"), "invitation-count")
        self.rebuild.assert_called_with({self.bob.pk})  # bob's search finds it now
        self.assertNotIn("secret", self.visible(self.carol))

    def test_declining_and_inviting_again(self):
        self.invite("/songs/secret/sharing/")
        self.client.force_login(self.bob)
        share = self.bob.shares.get()
        self.assertRedirects(self.post("/accounts/invitations/", {"share": share.pk, "decline": 1}),
                             "/accounts/invitations/")
        share.refresh_from_db()
        self.assertEqual(share.status, Share.Status.DECLINED)
        self.assertNotIn("secret", self.visible(self.bob))
        self.invite("/songs/secret/sharing/", role="edit")
        share.refresh_from_db()
        self.assertEqual((share.status, share.role), (Share.Status.PENDING, "edit"))

    def test_only_the_owner_shares_and_sees_sharing(self):
        self.client.force_login(self.alice)
        self.assertContains(self.client.get("/songs/secret/"), 'href="/songs/secret/sharing/"')
        Song.objects.filter(pk=self.song.pk).update(visibility=Visibility.PUBLIC)
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get("/songs/secret/"), "/sharing/")
        self.assertEqual(self.client.get("/songs/secret/sharing/").status_code, 404)

    def test_unknown_users_and_the_owner_themselves_cant_be_invited(self):
        for name in ("nobody", "alice", "site"):
            response = self.invite("/songs/secret/sharing/", username=name)
            self.assertEqual(response.status_code, 200)
        self.assertFalse(Share.objects.exists())

    def test_editors_edit_the_words_and_viewers_dont(self):
        self.invite("/songs/secret/sharing/")
        self.accept(self.bob)
        self.assertEqual(self.client.get("/songs/secret/edit/").status_code, 403)
        self.assertNotContains(self.client.get("/songs/secret/"), "/songs/secret/edit/")
        Share.objects.update(role="edit")
        page = self.client.get("/songs/secret/edit/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="title"')
        self.assertNotContains(page, 'name="visibility"')  # only the owner's
        self.assertNotContains(page, "editor__delete")

    def test_the_owner_changes_roles_and_takes_invitations_back(self):
        self.invite("/songs/secret/sharing/")
        self.accept(self.bob)
        share = self.bob.shares.get()
        self.client.force_login(self.alice)
        page = self.client.get("/songs/secret/sharing/")
        self.assertContains(page, "bob")
        self.assertRedirects(self.post("/songs/secret/sharing/", {"save": 1, f"role-{share.pk}": "edit"}),
                             "/songs/secret/")
        share.refresh_from_db()
        self.assertEqual(share.role, "edit")
        self.post("/songs/secret/sharing/", {"remove": share.pk})
        self.assertFalse(Share.objects.exists())
        self.assertNotIn("secret", self.visible(self.bob))
        self.rebuild.assert_called_with({self.bob.pk})

    def test_others_cant_answer_someone_elses_invitation(self):
        self.invite("/songs/secret/sharing/")
        share = self.bob.shares.get()
        self.client.force_login(self.carol)
        self.assertEqual(self.post("/accounts/invitations/", {"share": share.pk, "accept": 1}).status_code, 404)


class CollectionSharingTests(SharingTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/tags/{self.collection.pk}/sharing/"

    def test_sharing_a_collection_with_private_songs_asks_first(self):
        self.collection.items.create(song=self.song, added_by=self.alice)
        page = self.invite(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="confirm" value="1"')
        self.assertContains(page, "Secret Song")
        self.assertFalse(Share.objects.exists())

        self.invite(self.url, confirm=1)
        self.accept(self.bob)
        self.assertIn("secret", self.visible(self.bob))
        self.assertContains(self.client.get("/users/alice/tags/learn/"), "Secret Song")
        self.assertContains(self.client.get("/tags/"), "(alice)")  # on bob's Collections page
        self.assertEqual(song_audience(self.song), {self.alice.pk, self.bob.pk})

    def test_members_see_only_the_private_songs_their_owners_put_there(self):
        carols = make_song("carols", "Carol's Song", visibility=Visibility.PRIVATE)
        Song.objects.filter(pk=carols.pk).update(owner=self.carol)
        # Put there by alice, who can't see it (a superuser could): not carol's to share.
        CollectionItem.objects.create(collection=self.collection, song_id=carols.pk, added_by=self.alice)
        self.invite(self.url)
        self.accept(self.bob)
        self.assertNotIn("carols", self.visible(self.bob))

    def test_editors_add_songs_but_dont_change_visibility_share_or_delete(self):
        self.invite(self.url, role="edit")
        self.accept(self.bob)
        page = self.client.get(f"/tags/{self.collection.pk}/edit/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="visibility"')
        self.assertNotContains(page, "editor__delete")
        self.assertEqual(self.client.get(f"/tags/{self.collection.pk}/delete/").status_code, 404)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.post(f"/tags/{self.collection.pk}/songs/", {"add": make_song("pillow").pk})
        self.assertEqual(list(self.collection.songs.values_list("slug", flat=True)), ["pillow"])
        self.assertContains(self.client.get("/songs/pillow/"), f'value="{self.collection.pk}"')  # its checkbox

    def test_viewers_dont_edit(self):
        self.invite(self.url)
        self.accept(self.bob)
        self.assertEqual(self.client.get(f"/tags/{self.collection.pk}/edit/").status_code, 404)
        self.assertNotContains(self.client.get("/users/alice/tags/learn/"), "/edit/")

    def test_pending_invitations_give_nothing(self):
        self.invite(self.url)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get("/users/alice/tags/learn/").status_code, 404)
        self.assertNotContains(self.client.get("/tags/"), "(alice)")


class AddingPrivateSongsTests(SharingTestCase):
    """Putting one's own private song in a shared collection shares it: asked first."""

    def setUp(self):
        super().setUp()
        Share.objects.create(user=self.bob, collection=self.collection, status=Share.Status.ACCEPTED)
        self.client.force_login(self.alice)

    def test_in_the_collection_editor(self):
        url = f"/tags/{self.collection.pk}/songs/"
        self.assertEqual(self.post(url, {"add": self.song.pk}, HTTP_X_REQUESTED_WITH="fetch").status_code, 409)
        page = self.post(url, {"add": self.song.pk})  # without the script: a page that asks
        self.assertContains(page, '<input type="hidden" name="add" value="%d">' % self.song.pk)
        self.assertFalse(self.collection.items.exists())
        self.assertEqual(self.post(url, {"add": self.song.pk, "confirm": 1},
                                   HTTP_X_REQUESTED_WITH="fetch").status_code, 204)
        self.assertIn("secret", self.visible(self.bob))
        self.rebuild.assert_called_with({self.alice.pk, self.bob.pk})

    def test_with_the_song_pages_checkboxes(self):
        url = "/songs/secret/collections/"
        data = {"collection": [self.collection.pk]}
        self.assertEqual(self.post(url, data, HTTP_X_REQUESTED_WITH="fetch").status_code, 409)
        self.assertFalse(self.collection.items.exists())
        self.post(url, {**data, "confirm": 1}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(self.collection.items.exists())

    def test_in_the_song_editor(self):
        data = {"title": "Secret Song", "visibility": "private", "lyrics": "A line", "written_by": "",
                "source": "", "performed_by": "", "notes": "", "collections": [self.collection.pk]}
        page = self.post("/songs/secret/edit/", data)
        self.assertContains(page, 'name="confirm_sharing"')
        self.assertFalse(self.collection.items.exists())
        self.post("/songs/secret/edit/", {**data, "confirm_sharing": "on"})
        self.assertTrue(self.collection.items.exists())

    def test_public_songs_and_unshared_collections_arent_asked_about(self):
        review = own_collections(self.alice)["review"]
        url = f"/tags/{review.pk}/songs/"
        self.assertEqual(self.post(url, {"add": self.song.pk}, HTTP_X_REQUESTED_WITH="fetch").status_code, 204)


class UserSearchTests(SharingTestCase):
    def test_partial_matches_but_not_yourself_or_the_site(self):
        User.objects.create_user("site")
        User.objects.create_user("bobby")
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get("/sharing/users/?q=BO").json(), {"users": ["bob", "bobby"]})
        self.assertEqual(self.client.get("/sharing/users/?q=").json(), {"users": []})
        for q in ("ali", "sit"):
            self.assertEqual(self.client.get(f"/sharing/users/?q={q}").json(), {"users": []})
        self.client.logout()
        self.assertEqual(self.client.get("/sharing/users/?q=bo").status_code, 302)


class DeletedUsersTests(SharingTestCase):
    def test_their_shares_go_with_them(self):
        self.invite("/songs/secret/sharing/")
        self.bob.delete()
        self.assertFalse(Share.objects.exists())
        self.assertTrue(Collection.objects.filter(pk=self.collection.pk).exists())
