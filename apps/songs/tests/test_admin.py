import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.songbooks.models import Collection
from apps.songs.models import LyricVersion, Song

from .helpers import make_featured, make_song

LYRICS = "[verse]\nFirst line\nSecond line\n\n[chorus]\nThe chorus\n\n[verse]\nThird line\n\n[chorus]\n"
LONG_AGO = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)


class SongAdminTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("admin", password="x")
        self.client.force_login(self.admin)
        self.client.defaults["HTTP_HOST"] = "localhost"
        patcher = mock.patch("apps.songs.search.rebuild_in_background")
        self.build_index = patcher.start()
        self.addCleanup(patcher.stop)

    def post_song(self, url, lyrics=LYRICS, **fields):
        data = {
            "title": "New Song", "slug": "new-song", "kind": "song", "visibility": "public",
            "owner": self.admin.pk, "license": "", "created_0": "2026-12-04", "created_1": "12:00:00",
            "lyrics": lyrics, "source": "https://example.com", "performed_by": "Someone",
            "added_by": "", "notes": "",
            "collection_items-TOTAL_FORMS": "0", "collection_items-INITIAL_FORMS": "0",
            **fields,
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data)

    def test_add_a_song_with_bracket_lyrics(self):
        page = self.client.get("/admin/songs/song/add/")
        self.assertEqual(page.context["adminform"].form.initial["owner"], self.admin.pk)  # you, by default

        response = self.post_song("/admin/songs/song/add/")
        self.assertEqual(response.status_code, 302, response.content.decode()[:2000])

        song = Song.objects.get(slug="new-song")
        self.assertEqual(song.default_version.source, "https://example.com")
        self.assertEqual(song.default_version.performed_by, "Someone")
        self.assertEqual(
            [(s.type, s.is_repeat, s.text) for s in song.sections],
            [("verse", False, "First line\nSecond line"), ("chorus", False, "The chorus"),
             ("verse", False, "Third line"), ("chorus", True, "")],
        )
        # Search is rebuilt so it finds the new song.
        self.build_index.assert_called_once()

    def test_lyrics_problems_are_shown_with_line_numbers_and_nothing_is_saved(self):
        response = self.post_song("/admin/songs/song/add/", lyrics="[verse]\nA\n\n[chorus]\n\n[bridge]\nB\n")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Line 4: [chorus] repeat comes before the chorus is written out")
        self.assertContains(response, "Line 6: unknown section type [bridge]")
        self.assertFalse(Song.objects.exists())
        self.build_index.assert_not_called()

    def test_edit_page_shows_the_lyrics_and_saving_replaces_them(self):
        song = make_song("pillow", "Pillow", [("verse", "Old line"), ("chorus", "Old chorus"), ("chorus", "")])
        Song.objects.filter(pk=song.pk).update(updated_at=LONG_AGO)
        url = f"/admin/songs/song/{song.pk}/change/"

        page = self.client.get(url)
        self.assertEqual(page.context["adminform"].form.initial["lyrics"],
                         "Old line\n\n[chorus]\nOld chorus\n\n[chorus]")

        response = self.post_song(url, lyrics="[verse]\nNew line\n", title="Pillow", slug="pillow")
        self.assertEqual(response.status_code, 302)
        song.refresh_from_db()
        self.assertEqual([(s.type, s.text) for s in song.sections], [("verse", "New line")])
        self.assertEqual(song.versions.count(), 1)
        self.assertGreater(song.updated_at, LONG_AGO)

    def test_a_new_owner_gets_the_old_owners_versions(self):
        song = make_song("pillow")
        bob, carol = (get_user_model().objects.create_user(name) for name in ("bob", "carol"))
        second = LyricVersion.objects.create(song=song, owner=song.owner)
        carols = LyricVersion.objects.create(song=song, owner=carol)
        self.post_song(f"/admin/songs/song/{song.pk}/change/", slug="pillow", owner=bob.pk)
        self.assertEqual(dict(song.versions.values_list("pk", "owner")),
                         {song.default_version_id: bob.pk, second.pk: bob.pk, carols.pk: carol.pk})

    def test_a_slug_that_is_another_pages_address_is_refused(self):
        for slug in ("new", "public", "recent"):
            response = self.post_song("/admin/songs/song/add/", slug=slug)
            self.assertIn("slug", response.context["adminform"].form.errors)
        self.assertFalse(Song.objects.exists())

    def test_add_a_song_to_a_collection_from_its_page(self):
        featured = make_featured()
        response = self.post_song("/admin/songs/song/add/", **{
            "collection_items-TOTAL_FORMS": "1", "collection_items-0-collection": featured.pk,
            "collection_items-0-order": "0",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(Collection.objects.get(slug="featured").songs.values_list("slug", flat=True)),
                         ["new-song"])

    def test_a_private_song_cannot_be_featured(self):
        featured = make_featured()
        response = self.post_song("/admin/songs/song/add/", visibility="private", **{
            "collection_items-TOTAL_FORMS": "1", "collection_items-0-collection": featured.pk,
            "collection_items-0-order": "0",
        })
        self.assertContains(response, "Only Public charts can be featured")
        self.assertFalse(Song.objects.exists())

    def test_deleting_a_song_rebuilds_search(self):
        song = make_song("gone")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/admin/songs/song/{song.pk}/delete/", {"post": "yes"})
        self.assertFalse(Song.objects.exists())
        self.build_index.assert_called_once()

    def test_editing_a_version_saves_its_lyrics_and_dates_the_song(self):
        song = make_song("pillow", sections=[("verse", "Old")])
        Song.objects.filter(pk=song.pk).update(updated_at=LONG_AGO)
        version = song.default_version
        page = self.client.get(f"/admin/songs/lyricversion/{version.pk}/change/")
        self.assertEqual(page.context["adminform"].form.initial["lyrics"], "Old")

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(f"/admin/songs/lyricversion/{version.pk}/change/", {
                "song": song.pk, "owner": song.owner_id, "label": "", "lyrics": "[refrain]\nNew\n",
                "source": "", "performed_by": "", "added_by": "", "notes": "",
            })
        self.assertEqual(response.status_code, 302)
        song.refresh_from_db()
        self.assertEqual([(s.type, s.text) for s in song.sections], [("refrain", "New")])
        self.assertGreater(song.updated_at, LONG_AGO)
        self.assertEqual(song.updated_by, self.admin)
        self.build_index.assert_called_once()

    def test_deleting_the_default_version_makes_another_the_default(self):
        def delete_one(version):
            self.client.post(f"/admin/songs/lyricversion/{version.pk}/delete/", {"post": "yes"})

        def delete_from_the_list(version):
            self.client.post("/admin/songs/lyricversion/", {
                "action": "delete_selected", "_selected_action": [version.pk], "post": "yes"})

        for delete in (delete_one, delete_from_the_list):
            with self.subTest(delete.__name__):
                song = make_song(delete.__name__.replace("_", "-"))
                other = LyricVersion.objects.create(song=song, owner=self.admin)
                with self.captureOnCommitCallbacks(execute=True):
                    delete(song.default_version)
                song.refresh_from_db()
                self.assertEqual(song.default_version, other)
                with self.captureOnCommitCallbacks(execute=True):
                    delete(other)  # the last one: the song stays, without words
                song.refresh_from_db()
                self.assertIsNone(song.default_version)

    def test_song_and_collection_lists_load(self):
        make_featured([make_song("pillow")])
        for url in ("/admin/songs/song/", "/admin/songbooks/collection/", "/admin/songs/lyricversion/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
