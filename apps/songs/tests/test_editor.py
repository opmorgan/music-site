import datetime
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.songbooks.models import Collection, CollectionItem
from apps.songs.models import LyricVersion, Section, Song, Visibility

from .helpers import make_featured, make_song, own_collections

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

    def save_song(self, url="/songs/pillow/edit/", **fields):
        """Submit the editor, with fields changed from a plain public song."""
        return self.post(url, {"title": "Pillow", "visibility": "public", "lyrics": "[verse]\nNew\n",
                               "source": "", "performed_by": "", "notes": "", **fields})


class AddSongTests(EditorTestCase):
    def test_the_plus_menu_is_in_the_navbar_and_asks_visitors_to_log_in(self):
        page = self.get("/").content.decode()
        menu = page[page.index('<details class="navbar__add hover-menu">'):page.index("</details>")]
        self.assertIn('<a href="/songs/new/"><span aria-hidden="true">+</span> New song</a>', menu)
        self.assertIn('<a href="/tags/new/"><span aria-hidden="true">+</span> New collection</a>', menu)
        response = self.get("/songs/new/")
        self.assertRedirects(response, "/accounts/login/?next=/songs/new/", fetch_redirect_response=False)

    def test_a_new_song_is_private_and_belongs_to_its_author(self):
        make_song("send-me-the-pillow")
        self.client.force_login(self.alice)
        self.assertNotContains(self.get("/songs/new/"), "editor__delete")  # nothing to delete yet
        learn = own_collections(self.alice)["learn"]
        response = self.save_song(
            "/songs/new/", title="Send Me the Pillow", visibility="private", collections=[learn.pk],
            lyrics="[verse]\nSend me the pillow\n\n[chorus]\nThat you dream on\n\n[chorus]\n")
        song = Song.objects.get(title="Send Me the Pillow", owner=self.alice)
        self.assertEqual(song.slug, "send-me-the-pillow-2")  # the first slug was taken
        self.assertRedirects(response, "/songs/send-me-the-pillow-2/", fetch_redirect_response=False)
        self.assertEqual(song.visibility, Visibility.PRIVATE)
        self.assertEqual(song.default_version.owner, self.alice)
        self.assertEqual([(s.type, s.text) for s in song.sections],
                         [("verse", "Send me the pillow"), ("chorus", "That you dream on"), ("chorus", "")])
        self.assertEqual(list(learn.songs.all()), [song])
        self.rebuild.assert_called_once()

    def test_a_title_that_is_another_pages_address_gets_a_suffix(self):
        self.client.force_login(self.alice)
        for title in ("New", "Public", "Recent"):
            self.save_song("/songs/new/", title=title, visibility="private")
        self.assertEqual(sorted(Song.objects.values_list("slug", flat=True)), ["new-1", "public-1", "recent-1"])


class EditSongTests(EditorTestCase):
    def setUp(self):
        super().setUp()
        self.song = make_song("pillow", sections=[("verse", "Old")])  # owned by "tester"

    def test_only_the_owner_can_edit(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)
        self.assertEqual(self.save_song().status_code, 403)

    def test_the_owner_edits_the_title_and_lyrics(self):
        self.client.force_login(self.song.owner)
        page = self.get("/songs/pillow/edit/")
        self.assertContains(page, ">\n[verse]\nOld</textarea>")
        self.assertContains(page, "As performed by")
        self.assertRedirects(self.save_song(title="Pillow Song", written_by="Carl Butler"), "/songs/pillow/",
                             fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual(self.song.title, "Pillow Song")
        self.assertEqual(self.song.written_by, "Carl Butler")
        self.assertEqual([s.text for s in self.song.sections], ["New"])

    def test_the_editor_shows_and_saves_the_users_own_collections(self):
        owner = self.song.owner
        self.client.force_login(owner)
        mine = own_collections(owner)
        theirs = own_collections(self.alice)
        CollectionItem.objects.create(collection=mine["review"], song=self.song)
        CollectionItem.objects.create(collection=theirs["learn"], song=self.song)

        page = self.get("/songs/pillow/edit/")
        self.assertRegex(page.content.decode(), rf'value="{mine["review"].pk}" id="id_collections_\d" checked')
        self.assertNotContains(page, f'value="{theirs["learn"].pk}"')

        def in_collections():
            return set(CollectionItem.objects.filter(song=self.song).values_list("collection", flat=True))

        self.save_song(collections=[mine["learn"].pk])
        self.assertEqual(in_collections(), {mine["learn"].pk, theirs["learn"].pk})
        # Someone else's collection is refused, and nothing is saved.
        self.assertEqual(self.save_song(collections=[theirs["review"].pk]).status_code, 200)
        self.assertEqual(in_collections(), {mine["learn"].pk, theirs["learn"].pk})

    def test_a_verse_and_its_refrain_show_as_one_stanza(self):
        self.client.force_login(self.song.owner)
        self.save_song(lyrics="Verse line\n[refrain]\nRefrain line\n\nNext verse\n")
        page = self.get("/songs/pillow/").content.decode()
        self.assertEqual(page.count('<div class="stanza">'), 2)
        first = page.split('<div class="stanza">')[1]
        self.assertIn("Verse line", first)
        self.assertIn('<div class="lyrics-block set-off">', first)
        self.assertNotIn("Next verse", first)

    def test_staff_edit_what_the_site_owns(self):
        site = User.objects.create_user(settings.SITE_OWNER_USERNAME)
        Song.objects.filter(pk=self.song.pk).update(owner=site)
        LyricVersion.objects.filter(pk=self.song.default_version_id).update(owner=site)
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)
        self.alice.is_staff = True
        self.alice.save()
        self.assertEqual(self.save_song().status_code, 302)

    def test_superusers_edit_any_song_and_can_make_it_private_but_not_public(self):
        self.alice.is_superuser = True
        self.alice.save()
        self.client.force_login(self.alice)
        self.assertContains(self.get("/songs/pillow/edit/"), 'name="visibility"')
        self.save_song(visibility="private")
        self.song.refresh_from_db()
        self.assertEqual(self.song.visibility, Visibility.PRIVATE)

        # Now that it's private, she still sees and edits it.
        self.assertContains(self.get("/songs/pillow/"), 'href="/songs/pillow/edit/"')
        self.assertContains(self.get("/songs/"), "/songs/pillow/")
        page = self.get("/songs/pillow/edit/")
        self.assertContains(page, 'class="editor__title"')
        self.assertNotContains(page, 'name="visibility"')

        response = self.save_song(title="Fixed Title", written_by="Someone", visibility="public",
                             lyrics="[verse]\nFixed\n")
        self.assertRedirects(response, "/songs/pillow/", fetch_redirect_response=False)
        self.song.refresh_from_db()
        self.assertEqual((self.song.title, self.song.written_by), ("Fixed Title", "Someone"))
        self.assertEqual(self.song.visibility, Visibility.PRIVATE)
        self.assertEqual([s.text for s in self.song.sections], ["Fixed"])
        self.assertEqual(self.song.default_version.owner, self.song.owner)

    def test_a_version_owner_edits_their_version_but_not_the_song(self):
        version = LyricVersion.objects.create(song=self.song, owner=self.alice, label="mine")
        Section.objects.create(version=version, order=0, type="verse", text="Mine")
        self.client.force_login(self.alice)
        url = f"/songs/pillow/versions/{version.pk}/"
        self.assertContains(self.get(url), "Mine")
        page = self.get(url + "edit/")
        self.assertNotContains(page, 'class="editor__title"')
        self.assertEqual(self.get("/songs/pillow/edit/").status_code, 403)  # the default version

        response = self.save_song(url + "edit/", title="Hijacked", lyrics="[verse]\nChanged\n")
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
        own_collections(self.alice)["learn"].songs.add(self.song)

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

    def test_a_version_owner_cannot_delete_someone_elses_song(self):
        bob = User.objects.create_user("bob")
        LyricVersion.objects.filter(song=self.song).update(owner=bob)  # the only version
        self.client.force_login(bob)
        self.assertNotContains(self.get("/songs/pillow/edit/"), "editor__delete")
        self.assertEqual(self.post("/songs/pillow/delete/", {}).status_code, 403)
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


class SongPageTests(EditorTestCase):
    def test_everyone_sees_what_is_known_about_the_song_and_its_owner_an_edit_link(self):
        song = make_song("pillow")
        Song.objects.filter(pk=song.pk).update(written_by="Carl Butler")
        page = self.get("/songs/pillow/")
        self.assertContains(page, '<summary class="section-break">')
        self.assertContains(page, "<dt>written by</dt> <dd>Carl Butler</dd>")
        self.assertContains(page, "<dt>last modified</dt>")
        self.assertNotContains(page, "as performed by")  # blank, so left out
        self.assertNotContains(page, ">edit</a>")
        self.assertNotContains(page, "song-collections")

        self.client.force_login(song.owner)
        page = self.get("/songs/pillow/")
        self.assertContains(page, '<details class="song-more">')
        self.assertContains(page, 'href="/songs/pillow/edit/"')

    def test_last_modified_says_who_saved_the_song_last(self):
        song = make_song("pillow", sections=[("verse", "Old")])  # owned by "tester"
        self.client.force_login(song.owner)
        self.save_song()
        page = self.get("/songs/pillow/")
        self.assertRegex(page.content.decode(),
                         r'<dt>last modified by</dt> <dd>tester <span class="song-info__label">on</span> \w+ \d+, \d{4}</dd>')

    def test_last_modified_is_the_date_in_the_sites_time_zone(self):
        song = make_song("pillow")
        evening = datetime.datetime(2026, 12, 17, 1, 30, tzinfo=datetime.timezone.utc)  # 8:30 pm in New York
        Song.objects.filter(pk=song.pk).update(updated_at=evening)
        self.assertContains(self.get("/songs/pillow/"), "<dt>last modified</dt> <dd>December 16, 2026</dd>")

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

    def test_private_songs_are_seen_only_by_their_owner(self):
        song = make_song("secret", visibility=Visibility.PRIVATE)
        self.assertEqual(self.get("/songs/secret/").status_code, 404)
        self.assertNotContains(self.get("/songs/"), "/songs/secret/")
        self.client.force_login(self.alice)
        self.assertEqual(self.get("/songs/secret/").status_code, 404)
        self.client.force_login(song.owner)
        self.assertEqual(self.get("/songs/secret/").status_code, 200)
        self.assertContains(self.get("/songs/"), "/songs/secret/")


class DisplayTitleTests(EditorTestCase):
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
        mine = own_collections(self.alice)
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

    def test_signing_in_to_save_them_leads_back_to_the_song_unchanged(self):
        song = make_song("pillow")
        url = "/songs/pillow/collections/"
        learn = own_collections(self.alice)["learn"]
        learn.songs.add(song)
        self.assertRedirects(self.post(url, {}), f"/accounts/login/?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.alice)
        self.assertRedirects(self.get(url), "/songs/pillow/", fetch_redirect_response=False)
        self.assertEqual(list(learn.songs.all()), [song])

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
        # Not even the account that owns the collection, unless it's a superuser.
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
        self.save_song("/songs/secret/edit/", collections=[featured.pk])
        self.assertFalse(featured.items.exists())

    def test_the_editor_shows_featured_only_while_public_is_chosen(self):
        owner = make_song("mine", visibility=Visibility.PRIVATE).owner
        featured = make_featured()
        owner.is_superuser = True
        owner.save()
        self.client.force_login(owner)
        self.assertContains(self.get("/songs/mine/edit/"), '<label class="editor__featured" hidden>')

        response = self.save_song("/songs/mine/edit/", visibility="private", collections=[featured.pk])
        self.assertContains(response, "Only Public charts can be featured")
        self.assertFalse(featured.items.exists())

        self.save_song("/songs/mine/edit/", collections=[featured.pk])
        self.assertTrue(featured.items.exists())
        self.assertContains(self.get("/songs/mine/edit/"), '<label class="editor__featured"><input')

    def test_a_featured_song_made_private_leaves_featured(self):
        song = make_song("pillow")
        featured = make_featured([song])
        self.client.force_login(song.owner)
        self.save_song(visibility="private")
        song.refresh_from_db()
        self.assertEqual(song.visibility, Visibility.PRIVATE)
        self.assertFalse(featured.items.exists())
