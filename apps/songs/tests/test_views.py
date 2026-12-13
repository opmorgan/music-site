from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from apps.songbooks.models import Collection
from apps.songs.models import Song, Visibility
from apps.songs.templatetags.lyrics import truncate_at_word

from apps.songs.views import HOME_COLLECTIONS, HOME_RECENT, HOME_SONGS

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

    def test_visitors_see_the_featured_songs_then_the_recent_ones(self):
        make_song("other", "Another Song")
        page = self.client.get("/").content.decode()
        positions = [page.index(h) for h in ("Featured songs", '<h2 class="list-header"><a href="/songs/recent/">Recently added</a></h2>',
                                             "Another Song")]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("Browse", page)
        self.assertNotIn("see all", page)  # two songs, so all are shown

    def test_featured_shows_its_first_songs_then_see_all(self):
        Collection.objects.featured().songs.set(
            [make_song(f"song-{i}", f"Song {i}") for i in range(HOME_SONGS + 1)])
        page = self.client.get("/").content.decode()
        featured = page[page.index("Featured songs</a>"):page.index("Recently added")]
        self.assertEqual(featured.count('class="song-preview"'), HOME_SONGS)
        self.assertIn('<a href="/tags/featured/">see all</a>', featured)
        self.assertNotIn("Songs to learn", page)
        self.assertNotIn('href="/tags/">Collections</a></h2>', page)  # for users only
        self.assertIn("<title>Lyrics</title>", page)

    def test_recently_added_is_the_newest_songs_the_viewer_can_see(self):
        for i in range(HOME_RECENT + 1):
            make_song(f"song-{i}", f"Song {i}")
        make_song("secret", "Secret Song", visibility=Visibility.PRIVATE)
        page = self.client.get("/").content.decode()
        recent = page[page.index("Recently added"):]
        self.assertEqual(recent.count('class="song-preview"'), HOME_RECENT)
        self.assertLess(recent.index("Song 12"), recent.index("Song 11"))  # newest first
        self.assertNotIn("Song 0<", recent)  # the oldest: one too many
        self.assertNotIn("Secret Song", recent)
        self.assertIn('<a href="/songs/recent/">see all</a>', recent)
        page = self.client.get("/songs/recent/").content.decode()
        self.assertIn('<h1 class="list-header">Recently added</h1>', page)
        self.assertEqual(page.count('class="song-preview"'), HOME_RECENT + 2)  # and setUpTestData's
        self.assertLess(page.index("Song 12"), page.index("Song 0<"))

    def test_users_see_featured_then_their_collections_then_all_songs(self):
        self.client.force_login(self.alice)
        Collection.objects.personal(self.alice)["learn"].songs.add(make_song("mine", "My Song"))
        page = self.client.get("/").content.decode()
        headings = ['href="/tags/featured/">Featured songs</a></h2>', 'href="/tags/">Collections</a></h2>',
                    '<h2 class="list-header"><a href="/songs/recent/">Recently added</a></h2>']
        positions = [page.index(h) for h in headings]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(page.count("</h2>"), 3)  # no section for learn, call or review
        collections = page[positions[1]:positions[2]]
        self.assertRegex(collections, r'<a href="/tags/learn/">\s*<span class="collection-list__name">Songs to learn</span>')
        self.assertIn("(1 song)", collections)
        self.assertIn('href="/songs/public/"', collections)
        self.assertIn('href="/users/alice/songs/"', collections)
        self.assertNotIn("see all", collections)

    def test_the_home_page_shows_the_first_collections_then_see_all(self):
        site, _ = get_user_model().objects.get_or_create(username=settings.SITE_OWNER_USERNAME)
        for i in range(HOME_COLLECTIONS):  # with 3 own and 3 song lists, more than fit
            Collection.objects.create(owner=site, slug=f"extra-{i}", name=f"Extra {i}", visibility=Visibility.PUBLIC)
        self.client.force_login(self.alice)
        page = self.client.get("/").content.decode()
        collections = page[page.index('href="/tags/">Collections</a></h2>'):page.index("Recently added")]
        self.assertEqual(collections.count('class="collection-list__name"'), HOME_COLLECTIONS)
        self.assertIn('<a href="/tags/">see all</a>', collections)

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

    def test_collections_page_lists_each_collection(self):
        learn = Collection.objects.personal(self.alice)["learn"]
        for i in range(5):
            learn.songs.add(make_song(f"song-{i}", f"Song {i}"))
        learn.songs.add(make_song("secret", visibility=Visibility.PRIVATE))  # tester's: alice can't see it
        self.client.force_login(self.alice)
        page = self.client.get("/tags/").content.decode()
        positions = [page.index(h) for h in ("Songs to call", "Songs to review", "Songs to learn",
                                             "All songs", "All public songs", "Songs added by alice")]
        self.assertEqual(positions, sorted(positions))
        self.assertRegex(page, r'<a href="/songs/">\s*<span class="collection-list__name">All songs</span>\s*'
                               r'<span class="collection-list__count">\(6 songs\)</span>')
        self.assertIn('href="/songs/public/"', page)
        self.assertIn('href="/users/alice/songs/"', page)
        self.assertNotIn("Song 2", page)  # names only, no songs
        self.alice.is_superuser = True
        self.alice.save()
        self.assertNotContains(self.client.get("/tags/"), "Featured songs")  # the home page's
        self.assertRegex(page, r'<a href="/tags/learn/">\s*<span class="collection-list__name">Songs to learn</span>\s*'
                               r'<span class="collection-list__count">\(5 songs\)</span>\s*</a>')
        self.assertIn("(0 songs)", page)
        self.assertIn('<ul class="collection-list collection-list--columns">', page)  # six: two columns
        self.assertEqual(self.client.get("/tags/call/").status_code, 200)
        self.client.logout()
        page = self.client.get("/tags/").content.decode()
        self.assertIn('<ul class="collection-list">', page)  # a visitor's one row: one column
        self.assertIn("All songs", page)
        self.assertNotIn("All public songs", page)  # for visitors, the same songs

    def test_the_menu_for_visitors_and_for_users(self):
        page = self.client.get("/songs/")
        self.assertContains(page, 'href="/accounts/login/?next=/songs/">Sign In</a>')
        self.assertNotContains(page, 'href="/tags/"')
        self.client.force_login(self.alice)
        page = self.client.get("/songs/")
        self.assertContains(page, '<a href="/tags/">Collections</a>', count=1)
        self.assertNotContains(page, 'href="/tags/learn/"')
        self.assertContains(page, "<summary>alice</summary>")
        self.assertContains(page, '<a href="/users/alice/">Profile</a>')
        self.assertContains(page, '<a href="/accounts/">Account</a>')
        self.assertContains(page, 'action="/accounts/logout/"')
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
        response = self.client.get("/tags/")
        self.assertContains(response, 'aria-current="page" class="active" href="/tags/"')
        response = self.client.get("/tags/learn/")
        self.assertContains(response, 'aria-current="true" class="ancestor" href="/tags/"')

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


class ProfileTests(TestCase):
    """Profiles, the songs a user added, the public songs, and the Account page."""

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.alice = users.create_user("alice")
        cls.bob = users.create_user("bob")
        cls.mine = make_song("mine", "My Public Song")
        cls.secret = make_song("secret", "My Private Song", visibility=Visibility.PRIVATE)
        make_song("theirs", "Someone Else's Song")
        Song.objects.filter(slug__in=["mine", "secret"]).update(owner=cls.alice)

    def setUp(self):
        self.client.defaults["HTTP_HOST"] = "localhost"

    def test_others_see_only_the_public_songs_a_user_added(self):
        self.client.force_login(self.bob)
        self.assertContains(self.client.get("/users/alice/"), "Songs added by <em>alice</em>")
        self.assertContains(self.client.get("/users/alice/songs/"), "Songs added by alice")
        for url in ("/users/alice/", "/users/alice/songs/"):
            page = self.client.get(url)
            self.assertContains(page, "My Public Song")
            self.assertNotContains(page, "My Private Song")
            self.assertNotContains(page, "Someone Else")
        self.assertNotContains(self.client.get("/users/alice/"), "<h1")

    def test_users_see_all_the_songs_they_added(self):
        self.client.force_login(self.alice)
        for url in ("/users/alice/", "/users/alice/songs/"):
            self.assertContains(self.client.get(url), "My Private Song")

    def test_profiles_list_only_public_collections(self):
        learn = Collection.objects.personal(self.alice)["learn"]
        learn.songs.add(self.mine)
        page = self.client.get("/users/alice/")
        self.assertNotContains(page, "Songs to learn")
        self.assertNotContains(page, "Public collections")
        self.assertEqual(self.client.get("/users/alice/tags/learn/").status_code, 404)
        learn.visibility = Visibility.PUBLIC
        learn.save()
        page = self.client.get("/users/alice/")
        self.assertContains(page, "Public collections")
        self.assertContains(page, '<a href="/users/alice/tags/learn/">')
        page = self.client.get("/users/alice/tags/learn/")
        self.assertContains(page, "My Public Song")

    def test_unknown_users_are_404(self):
        self.assertEqual(self.client.get("/users/nobody/").status_code, 404)
        self.assertEqual(self.client.get("/users/nobody/songs/").status_code, 404)

    def test_all_public_songs(self):
        self.client.force_login(self.alice)
        page = self.client.get("/songs/public/")
        self.assertContains(page, '<h1 class="list-header">All public songs</h1>')
        self.assertContains(page, "My Public Song")
        self.assertNotContains(page, "My Private Song")
        self.assertContains(self.client.get("/songs/"), "My Private Song")

    def test_account_page(self):
        self.assertEqual(self.client.get("/accounts/").status_code, 302)  # to sign in
        self.client.force_login(self.alice)
        page = self.client.get("/accounts/")
        self.assertContains(page, 'href="/accounts/email/"')
        self.assertContains(page, 'href="/accounts/password/change/"')
