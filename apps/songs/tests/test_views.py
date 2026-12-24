import re

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from apps.songbooks.models import Collection, Share
from apps.songs.models import Song, Visibility
from apps.songs.templatetags.lyrics import truncate_at_word

from apps.songs.views import HOME_COLLECTIONS, HOME_RECENT, HOME_SONGS

from .helpers import make_featured, make_song, own_collections


class TruncateAtWordTests(SimpleTestCase):
    def test_cuts_at_the_last_space_within_the_limit(self):
        for text, limit, expected in (
            ("one two", 70, "one two"),
            ("aaa bbb ccc", 9, "aaa bbb..."),
            ("aaa bbb ccc", 7, "aaa bbb..."),  # a word ending exactly at the limit is kept
            ("abcdefghij", 4, "abcd..."),  # one long word
        ):
            with self.subTest(text=text, limit=limit):
                self.assertEqual(truncate_at_word(text, limit), expected)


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

    def test_a_private_featured_collection_is_not_shown(self):
        Collection.objects.filter(slug="featured").update(visibility=Visibility.PRIVATE)
        self.assertNotContains(self.client.get("/"), "Featured songs")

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
        own_collections(self.alice)["learn"].songs.add(make_song("mine", "My Song"))
        page = self.client.get("/").content.decode()
        headings = ['href="/tags/featured/">Featured songs</a></h2>', 'href="/tags/">Collections</a></h2>',
                    '<h2 class="list-header"><a href="/songs/recent/">Recently added</a></h2>']
        positions = [page.index(h) for h in headings]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(page.count("</h2>"), 3)  # no section for learn, call or review
        collections = page[positions[1]:positions[2]]
        self.assertRegex(collections, r'<a href="/users/alice/tags/learn/">\s*<span class="collection-list__name">Songs to learn</span>')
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

    def test_every_user_starts_with_their_own_learn_review_and_call(self):
        own_collections(self.alice)["learn"].songs.add(make_song("mine", "My Song"))
        self.assertEqual([c.name for c in self.alice.collections.all()],
                         ["Songs to call", "Songs to review", "Songs to learn"])
        self.assertFalse(Collection.objects.filter(owner__username=settings.SITE_OWNER_USERNAME,
                                                   slug="learn").exists())
        bob = get_user_model().objects.create_user("bob")
        self.client.force_login(bob)
        self.assertNotContains(self.client.get("/users/bob/tags/learn/"), "My Song")
        self.assertEqual(self.client.get("/users/alice/tags/learn/").status_code, 404)  # private
        self.client.force_login(self.alice)
        self.assertContains(self.client.get("/users/alice/tags/learn/"), "My Song")
        self.assertContains(self.client.get("/tags/"), 'href="/users/alice/tags/learn/"')

    def test_a_deleted_default_collection_stays_deleted(self):
        own_collections(self.alice)["learn"].delete()
        self.client.force_login(self.alice)
        self.client.get("/tags/")
        self.client.get("/songs/pillow/")
        self.assertNotIn("learn", own_collections(self.alice))
        self.assertEqual(self.client.get("/tags/learn/").status_code, 404)

    def test_the_old_addresses_lead_to_the_users_own(self):
        self.assertRedirects(self.client.get("/tags/learn/"), "/accounts/login/?next=/tags/learn/",
                             fetch_redirect_response=False)
        self.client.force_login(self.alice)
        self.assertRedirects(self.client.get("/tags/learn/"), "/users/alice/tags/learn/")

    def test_collections_page_lists_each_collection(self):
        learn = own_collections(self.alice)["learn"]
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
        self.assertRegex(page, r'<a href="/users/alice/tags/learn/">\s*<span class="collection-list__name">Songs to learn</span>\s*'
                               r'<span class="collection-list__count">\(5 songs\)</span>\s*</a>')
        self.assertIn("(0 songs)", page)
        self.assertIn('<ul class="collection-list collection-list--columns">', page)  # six: two columns
        self.assertEqual(self.client.get("/users/alice/tags/call/").status_code, 200)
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
        self.assertContains(page, "<summary data-href=\"/tags/\">Collections</summary>", count=1)
        self.assertNotContains(page, 'href="/tags/learn/"')
        self.assertContains(page, "<summary data-href=\"/users/alice/\">alice</summary>")
        self.assertContains(page, '<a href="/users/alice/">Profile</a>')
        self.assertContains(page, '<a href="/accounts/">Account</a>')
        self.assertContains(page, 'action="/accounts/logout/"')
        self.assertNotContains(page, "Sign In")

    def test_song_page(self):
        make_song("test-song", "Test Song", [
            ("verse", "Verse one"), ("chorus", "The chorus"), ("verse", "Verse two"), ("chorus", ""),
            ("Refrain", "A refrain"), ("bridge", "The bridge"),
        ])
        response = self.client.get("/songs/test-song/")
        self.assertContains(response, "<title>Test Song | Lyrics</title>")
        self.assertContains(response, '<div class="lyrics-block">', count=3)
        self.assertContains(response, '<div class="lyrics-block set-off">', count=2)
        self.assertContains(response, '<div class="lyrics-block set-off" data-pagefind-ignore>', count=1)
        self.assertContains(response, '<span class="lyric-line">The chorus</span>', count=2)

    def test_the_collections_menu(self):
        """New and all; the user's own collections, in their order, then those
        shared with them (accepted), by name; Manage: each part under a line."""
        bob = get_user_model().objects.create_user("bob")
        self.client.force_login(self.alice)
        for order, slug in enumerate(["review", "learn", "call"]):
            self.alice.collections.filter(slug=slug).update(order=order)
        for name in ("Zebra songs", "Apple songs"):
            shared = Collection.objects.create(owner=bob, name=name, slug=name.split()[0].lower())
            Share.objects.create(user=self.alice, collection=shared, status=Share.Status.ACCEPTED)
        unaccepted = Collection.objects.create(owner=bob, name="Not yet", slug="not-yet")
        Share.objects.create(user=self.alice, collection=unaccepted)
        page = self.client.get("/songs/").content.decode()
        start = page.index(">Collections</summary>")
        menu = page[start:page.index("</details>", start)]
        line = ("", 'role="separator"')
        self.assertEqual(re.findall(r'href="([^"]+)"|(role="separator")', menu), [
            ("/users/alice/tags/review/", ""), ("/users/alice/tags/learn/", ""), ("/users/alice/tags/call/", ""), line,
            ("/users/bob/tags/apple/", ""), ("/users/bob/tags/zebra/", ""), line,
            ("/tags/new/", ""), ("/tags/manage/", "")])
        self.assertIn('Apple songs <span class="private-mark">(bob)</span>', menu)

    def test_unknown_pages_are_404(self):
        for url in ("/songs/no-such-song/", "/tags/no-such-tag/", "/users/nobody/", "/users/nobody/songs/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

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

    def test_users_see_all_the_songs_they_added_and_others_only_the_public_ones(self):
        self.client.force_login(self.bob)
        self.assertContains(self.client.get("/users/alice/"), "Songs added by <em>alice</em>")
        self.assertContains(self.client.get("/users/alice/songs/"), "Songs added by alice")
        for url in ("/users/alice/", "/users/alice/songs/"):
            page = self.client.get(url)
            self.assertContains(page, "My Public Song")
            self.assertNotContains(page, "My Private Song")
            self.assertNotContains(page, "Someone Else")
        self.assertNotContains(self.client.get("/users/alice/"), "<h1")

        self.client.force_login(self.alice)
        for url in ("/users/alice/", "/users/alice/songs/"):
            self.assertContains(self.client.get(url), "My Private Song")

    def test_profiles_list_only_public_collections(self):
        learn = own_collections(self.alice)["learn"]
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
