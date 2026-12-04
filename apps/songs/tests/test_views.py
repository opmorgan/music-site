import io

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.songs.templatetags.lyrics import truncate_at_word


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
        response = self.client.get("/songs/pillow/")
        self.assertContains(response, "<title>Send Me the Pillow That You Dream On | Lyrics</title>", html=False)
        self.assertContains(response, '<div class="lyrics-block chorus repeat" data-pagefind-ignore>', count=3)
        # Browse is the menu ancestor of a song page.
        self.assertContains(response, 'aria-current="true" class="ancestor" href="/songs/"')

    def test_menu_item_is_active_on_its_own_page(self):
        response = self.client.get("/tags/learn/")
        self.assertContains(response, 'aria-current="page" class="active" href="/tags/learn/"')

    def test_draft_songs_are_hidden(self):
        self.assertEqual(self.client.get("/songs/ballad-of-lucy-gray-baird/").status_code, 404)
        self.assertNotContains(self.client.get("/songs/"), "Lucy Gray Baird")

    def test_unknown_pages_are_404(self):
        self.assertEqual(self.client.get("/songs/no-such-song/").status_code, 404)
        self.assertEqual(self.client.get("/tags/no-such-tag/").status_code, 404)

    def test_footer_shows_last_updated(self):
        self.assertContains(self.client.get("/songs/"), "<p>Last updated ")
