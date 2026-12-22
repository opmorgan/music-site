from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.songs.models import Song, Visibility
from apps.songs.tests.helpers import make_featured, make_song, own_collections

from .models import Collection, add_song

User = get_user_model()


class CollectionTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice")
        self.bob = User.objects.create_user("bob")
        self.client.defaults["HTTP_HOST"] = "localhost"
        self.client.force_login(self.alice)

    def new_collection(self, **fields):
        data = {"name": "Fiddle tunes", "description": "", "visibility": "private", **fields}
        return self.client.post("/tags/new/", data)


class NewCollectionTests(CollectionTestCase):
    def test_saving_a_new_collection_leads_to_it(self):
        self.assertContains(self.client.get("/tags/new/"), "collection-search")
        response = self.new_collection()
        collection = Collection.objects.get(name="Fiddle tunes")
        self.assertRedirects(response, "/users/alice/tags/fiddle-tunes/")
        self.assertEqual((collection.owner, collection.slug, collection.visibility),
                         (self.alice, "fiddle-tunes", Visibility.PRIVATE))
        self.assertEqual([c.name for c in self.alice.collections.all()][-1], "Fiddle tunes")  # last

    def test_a_new_collection_takes_the_songs_added_before_saving_it(self):
        first, second = make_song("first"), make_song("second")
        hidden = make_song("hidden")
        Song.objects.filter(pk=hidden.pk).update(owner=self.bob, visibility=Visibility.PRIVATE)
        add = [second.pk, hidden.pk, first.pk, second.pk]  # bob's private song, which alice can't see, and again
        # Unsaved (no name), the page keeps them, in their order.
        page = self.new_collection(name="", songs=add)
        self.assertEqual(page.status_code, 200)
        self.assertEqual([s.pk for s in page.context["songs"]], [second.pk, first.pk])
        self.assertContains(page, f'name="songs" value="{second.pk}"')
        self.new_collection(songs=add)
        collection = Collection.objects.get(name="Fiddle tunes")
        self.assertEqual(list(collection.songs.order_by("collection_items__order")), [second, first])
        self.assertEqual({i.added_by for i in collection.items.all()}, {self.alice})

    def test_slugs_are_unique_and_not_reserved_and_featured_is_the_sites(self):
        for name in ("Fiddle tunes", "Fiddle tunes", "New", "Manage"):
            self.new_collection(name=name)
        self.assertEqual(sorted(self.alice.collections.values_list("slug", flat=True)),
                         ["call", "fiddle-tunes", "fiddle-tunes-2", "learn", "manage-2", "new-2", "review"])
        response = self.new_collection(name=" Featured ")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.alice.collections.filter(name__iexact="featured").exists())

    def test_visitors_are_asked_to_sign_in(self):
        self.client.logout()
        self.assertRedirects(self.client.get("/tags/new/"), "/accounts/login/?next=/tags/new/",
                             fetch_redirect_response=False)

    def test_the_collections_page_has_a_closed_menu_with_new_and_manage(self):
        page = self.client.get("/tags/").content.decode()
        menu = page[page.index('<details class="song-more">'):]
        self.assertIn('href="/tags/new/"', menu)
        self.assertIn('href="/tags/manage/"', menu)
        self.client.logout()
        self.assertNotContains(self.client.get("/tags/"), "song-more")


class EditCollectionTests(CollectionTestCase):
    def setUp(self):
        super().setUp()
        self.learn = own_collections(self.alice)["learn"]
        self.url = f"/tags/{self.learn.pk}/edit/"

    def test_renaming_keeps_the_address(self):
        response = self.client.post(self.url, {"name": "Tunes to learn", "description": "Soon",
                                               "visibility": "public"})
        self.assertRedirects(response, "/users/alice/tags/learn/")
        self.learn.refresh_from_db()
        self.assertEqual((self.learn.name, self.learn.slug, self.learn.description, self.learn.visibility),
                         ("Tunes to learn", "learn", "Soon", Visibility.PUBLIC))

    def test_saving_puts_the_songs_in_the_editors_order(self):
        a, b, c, late = (make_song(slug) for slug in ("a", "b", "c", "late"))
        for song in (a, b, c, late):
            add_song(self.learn, song, self.alice)
        page = self.client.get(self.url)
        self.assertContains(page, 'class="collection-songs__move"', count=10)  # ↑ and ↓ each, and the empty row's
        # late was added (by someone else, say) after the editor opened.
        self.client.post(self.url, {"name": "Songs to learn", "description": "", "visibility": "private",
                                    "songs": [c.pk, a.pk, b.pk, 999999]})
        self.assertEqual(list(self.learn.songs.order_by("collection_items__order")), [c, a, b, late])

    def test_only_the_owner_edits_and_sees_edit(self):
        self.assertContains(self.client.get("/users/alice/tags/learn/"), f'href="{self.url}"')
        self.learn.visibility = Visibility.PUBLIC
        self.learn.save()
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get("/users/alice/tags/learn/"), self.url)
        for url in (self.url, f"/tags/{self.learn.pk}/delete/"):
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(f"/tags/{self.learn.pk}/songs/", {"add": make_song("pillow").pk})
                         .status_code, 404)
        self.assertFalse(self.learn.items.exists())

    def test_songs_are_added_and_taken_out_at_once(self):
        pillow, secret = make_song("pillow"), make_song("secret", visibility=Visibility.PRIVATE)
        url = f"/tags/{self.learn.pk}/songs/"
        response = self.client.post(url, {"add": pillow.pk}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.status_code, 204)
        self.client.post(url, {"add": pillow.pk}, HTTP_X_REQUESTED_WITH="fetch")  # twice: still once
        self.assertEqual(list(self.learn.songs.all()), [pillow])
        self.assertContains(self.client.get(self.url), f'name="remove" value="{pillow.pk}"')
        self.assertEqual(self.client.post(url, {"add": secret.pk}).status_code, 404)  # tester's, private
        self.assertEqual(self.client.post(url, {"add": "x"}).status_code, 404)

        response = self.client.post(url, {"remove": pillow.pk})  # without the script
        self.assertRedirects(response, self.url)
        self.assertFalse(self.learn.items.exists())

    def test_deleting_asks_first_and_keeps_the_songs(self):
        self.learn.songs.add(make_song("pillow"))
        url = f"/tags/{self.learn.pk}/delete/"
        self.assertContains(self.client.get(url), f'href="{self.url}">Cancel</a>')
        self.assertContains(self.client.get(url + "?from=manage"), 'href="/tags/manage/">Cancel</a>')
        self.assertRedirects(self.client.post(url), "/tags/")
        self.assertFalse(Collection.objects.filter(pk=self.learn.pk).exists())
        self.assertEqual(self.client.get("/songs/pillow/").status_code, 200)


class FeaturedTests(CollectionTestCase):
    def test_only_superusers_edit_featured_which_takes_only_public_songs_and_stays(self):
        featured = make_featured()
        url = f"/tags/{featured.pk}/"
        self.assertEqual(self.client.get(url + "edit/").status_code, 404)
        self.alice.is_superuser = True
        self.alice.save()
        self.assertContains(self.client.get("/tags/featured/"), f'href="{url}edit/"')
        self.assertNotContains(self.client.get(url + "edit/"), "editor__delete")
        self.assertEqual(self.client.get(url + "delete/").status_code, 404)
        response = self.client.post(url + "songs/", {"add": make_song("secret", visibility=Visibility.PRIVATE).pk},
                                    HTTP_X_REQUESTED_WITH="fetch")
        self.assertNotEqual(response.status_code, 204)
        self.assertFalse(featured.items.exists())
        self.client.post(url + "songs/", {"add": make_song("pillow").pk})
        self.assertTrue(featured.items.exists())


class ManageCollectionsTests(CollectionTestCase):
    def test_rename_and_reorder(self):
        call, review, learn = self.alice.collections.all()
        page = self.client.get("/tags/manage/")
        self.assertContains(page, 'name="form-0-ORDER"')
        self.assertNotContains(page, "/tags/featured/")
        response = self.client.post("/tags/manage/", {
            "form-TOTAL_FORMS": 3, "form-INITIAL_FORMS": 3,
            "form-0-id": call.pk, "form-0-name": "Call", "form-0-ORDER": 3,
            "form-1-id": review.pk, "form-1-name": "Review", "form-1-ORDER": 1,
            "form-2-id": learn.pk, "form-2-name": "Learn", "form-2-ORDER": 2,
        })
        self.assertRedirects(response, "/tags/")
        self.assertEqual([c.name for c in self.alice.collections.all()], ["Review", "Learn", "Call"])

    def test_only_their_own(self):
        theirs = own_collections(self.bob)["learn"]
        self.client.post("/tags/manage/", {
            "form-TOTAL_FORMS": 1, "form-INITIAL_FORMS": 1,
            "form-0-id": theirs.pk, "form-0-name": "Mine now", "form-0-ORDER": 1,
        })
        theirs.refresh_from_db()
        self.assertEqual(theirs.name, "Songs to learn")
        self.assertEqual(Collection.objects.count(), 6)  # nothing new either


class SearchIdTests(CollectionTestCase):
    def test_song_pages_give_search_their_id(self):
        song = make_song("pillow")
        self.assertContains(self.client.get("/songs/pillow/"),
                            f'data-pagefind-meta="title[data-search-title], song_id[data-song-id]" '
                            f'data-song-id="{song.pk}"')


class HoverMenuTests(CollectionTestCase):
    def test_the_header_menus_open_on_hover(self):
        page = self.client.get("/").content.decode()
        self.assertEqual(page.count('hover-menu"'), 3)  # +, Collections and the account menu
        self.assertIn("js/menus.js", page)
