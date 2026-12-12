from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from apps.songbooks.models import Collection
from apps.songs.models import Visibility
from apps.songs.templatetags.lyrics import truncate_at_word

from apps.songs.views import HOME_SONGS

from .helpers import make_featured, make_song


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
    @classmethod
    def setUpTestData(cls):
        make_featured([make_song("pillow", "Send Me the Pillow")])
        cls.alice = get_user_model().objects.create_user("alice")

    def setUp(self):
        self.client.defaults["HTTP_HOST"] = "localhost"

    def test_visitors_see_the_featured_songs_then_all_songs(self):
        make_song("other", "Another Song")
        page = self.client.get("/").content.decode()
        positions = [page.index(h) for h in ("Featured songs", 'href="/songs/">All songs', "Another Song")]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("Browse", page)
        self.assertNotIn("see all", page)  # two songs, so all are shown

    def test_groups_show_their_first_songs_then_see_all(self):
        for i in range(HOME_SONGS + 1):
            make_song(f"song-{i}", f"Song {i}")
        page = self.client.get("/").content.decode()
        all_songs = page[page.index('All songs</a>'):]
        self.assertEqual(all_songs.count('class="song-preview"'), HOME_SONGS)
        self.assertIn('<a href="/songs/">see all</a>', all_songs)
        self.assertNotIn("Songs to learn", page)
        self.assertIn("<title>Lyrics</title>", page)

    def test_users_also_see_their_own_lists_with_songs_in_them(self):
        self.client.force_login(self.alice)
        Collection.objects.personal(self.alice)["learn"].songs.add(make_song("mine", "My Song"))
        page = self.client.get("/").content.decode()
        Collection.objects.personal(self.alice)["call"].songs.add(make_song("calling", "Calling Song"))
        page = self.client.get("/").content.decode()
        positions = [page.index(h) for h in ("Featured songs", "Songs to call", "Songs to learn", 'All songs</a>')]
        self.assertEqual(positions, sorted(positions))
        self.assertGreater(page.index("My Song"), page.index("Songs to learn"))
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("Songs to review", page)  # empty

    def test_learn_and_review_are_each_users_own(self):
        Collection.objects.personal(self.alice)["learn"].songs.add(make_song("mine", "My Song"))
        self.assertRedirects(self.client.get("/tags/learn/"), "/accounts/login/?next=/tags/learn/",
                             fetch_redirect_response=False)
        bob = get_user_model().objects.create_user("bob")
        self.client.force_login(bob)
        self.assertNotContains(self.client.get("/tags/learn/"), "My Song")
        self.client.force_login(self.alice)
        self.assertContains(self.client.get("/tags/learn/"), "My Song")
        self.assertContains(self.client.get("/tags/"), 'href="/tags/learn/"')

    def test_collections_page_previews_each_collection(self):
        learn = Collection.objects.personal(self.alice)["learn"]
        for i in range(5):
            learn.songs.add(make_song(f"song-{i}", f"Song {i}"))
        self.client.force_login(self.alice)
        page = self.client.get("/tags/").content.decode()
        positions = [page.index(h) for h in ("Featured songs", "Songs to call", "Songs to review", "Songs to learn")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Song 2", page)
        self.assertNotIn("Song 3", page)  # only the first three
        self.assertIn('<a href="/tags/learn/">see all</a>', page)
        self.assertEqual(self.client.get("/tags/call/").status_code, 200)

    def test_the_menu_for_visitors_and_for_users(self):
        page = self.client.get("/songs/")
        self.assertContains(page, 'href="/accounts/login/?next=/songs/">Sign In</a>')
        self.assertNotContains(page, 'href="/tags/learn/"')
        self.client.force_login(self.alice)
        page = self.client.get("/songs/")
        self.assertContains(page, 'href="/tags/learn/"')
        self.assertContains(page, "<summary>alice</summary>")
        self.assertContains(page, 'action="/accounts/logout/"')
        self.assertContains(page, '<a href="/tags/">Collections</a>')
        self.assertNotContains(page, "Sign In")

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

    def test_menu_item_is_active_on_its_own_page(self):
        self.client.force_login(self.alice)
        response = self.client.get("/tags/learn/")
        self.assertContains(response, 'aria-current="page" class="active" href="/tags/learn/"')

    def test_private_songs_are_hidden(self):
        make_song("secret", "Secret Song", [("verse", "Hidden")], visibility=Visibility.PRIVATE)
        self.assertEqual(self.client.get("/songs/secret/").status_code, 404)
        self.assertNotContains(self.client.get("/songs/"), "Secret Song")

    def test_unknown_pages_are_404(self):
        self.assertEqual(self.client.get("/songs/no-such-song/").status_code, 404)
        self.assertEqual(self.client.get("/tags/no-such-tag/").status_code, 404)

    def test_the_sign_in_page_is_a_card_without_placeholders(self):
        page = self.client.get("/accounts/login/")
        self.assertContains(page, '<form class="password-card"')
        self.assertContains(page, '<label for="id_login">Username or email</label>')
        self.assertContains(page, 'class="password-field password-field--checkbox"')
        self.assertContains(page, 'href="/accounts/signup/"')
        self.assertContains(page, 'href="/accounts/password/reset/"')
        self.assertNotContains(page, 'placeholder="Username')

    def test_signing_in(self):
        carol = get_user_model().objects.create_user("carol", "carol@example.com", "a long pass phrase")
        EmailAddress.objects.create(user=carol, email=carol.email, verified=True, primary=True)
        response = self.client.post("/accounts/login/", {"login": "carol", "password": "a long pass phrase"})
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get("/songs/"), "<summary>carol</summary>")

    def test_footer_shows_only_last_updated(self):
        self.client.force_login(self.alice)
        footer = self.client.get("/songs/").content.decode().split("<footer>")[1]
        self.assertIn("<p>Last updated ", footer)
        self.assertNotIn("alice", footer)
