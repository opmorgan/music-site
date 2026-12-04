import io

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.songs.models import LyricVersion, Section, Song, Visibility
from apps.songs.templatetags.lyrics import truncate_at_word


def make_song(slug, title, sections, visibility=Visibility.PUBLIC):
    """A song with sections given as (type, text) pairs; empty text is a repeat."""
    owner, _ = get_user_model().objects.get_or_create(username="tester")
    song = Song.objects.create(title=title, slug=slug, owner=owner, visibility=visibility)
    song.default_version = LyricVersion.objects.create(song=song)
    song.save()
    Section.objects.bulk_create(
        Section(version=song.default_version, order=i, type=t, text=text, is_repeat=not text)
        for i, (t, text) in enumerate(sections)
    )
    return song


class TruncateAtWordTests(SimpleTestCase):
    def test_short_text_is_unchanged(self):
        self.assertEqual(truncate_at_word("one two", 70), "one two")

    def test_cuts_at_the_last_space_within_the_limit(self):
        self.assertEqual(truncate_at_word("aaa bbb ccc", 9), "aaa bbb...")

    def test_word_ending_exactly_at_the_limit_is_kept(self):
        self.assertEqual(truncate_at_word("aaa bbb ccc", 7), "aaa bbb...")

    def test_one_long_word_is_cut(self):
        self.assertEqual(truncate_at_word("abcdefghij", 4), "abcd...")


class PageTests(TestCase):
    """The pages match the Hugo site. scripts/parity_check.py compares every page in full."""

    @classmethod
    def setUpTestData(cls):
        call_command("import_hugo", stdout=io.StringIO())

    def setUp(self):
        self.client.defaults["HTTP_HOST"] = "localhost"

    def test_home_shows_the_three_groups_in_order(self):
        page = self.client.get("/").content.decode()
        positions = [page.index(h) for h in ("Featured songs", "Songs to learn", "Songs to review")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("<title>Lyrics</title>", page)

    def test_song_page(self):
        make_song("test-song", "Test Song", [
            ("verse", "Verse one"), ("chorus", "The chorus"), ("verse", "Verse two"), ("chorus", ""),
            ("refrain", "A refrain"),
        ])
        response = self.client.get("/songs/test-song/")
        self.assertContains(response, "<title>Test Song | Lyrics</title>")
        self.assertContains(response, '<div class="lyrics-block chorus">', count=1)
        self.assertContains(response, '<div class="lyrics-block chorus repeat" data-pagefind-ignore>', count=1)
        self.assertContains(response, '<div class="lyrics-block refrain">', count=1)
        # Browse is the menu ancestor of a song page.
        self.assertContains(response, 'aria-current="true" class="ancestor" href="/songs/"')

    def test_menu_item_is_active_on_its_own_page(self):
        response = self.client.get("/tags/learn/")
        self.assertContains(response, 'aria-current="page" class="active" href="/tags/learn/"')

    def test_private_songs_are_hidden(self):
        make_song("secret", "Secret Song", [("verse", "Hidden")], visibility=Visibility.PRIVATE)
        self.assertEqual(self.client.get("/songs/secret/").status_code, 404)
        self.assertNotContains(self.client.get("/songs/"), "Secret Song")

    def test_unknown_pages_are_404(self):
        self.assertEqual(self.client.get("/songs/no-such-song/").status_code, 404)
        self.assertEqual(self.client.get("/tags/no-such-tag/").status_code, 404)

    def test_footer_shows_last_updated(self):
        self.assertContains(self.client.get("/songs/"), "<p>Last updated ")
