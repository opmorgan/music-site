import gzip
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from apps.songs.models import Visibility
from django.contrib.auth import get_user_model

from apps.songs.search import (
    build_index, build_private_indexes, collapse_block_whitespace, rebuild_in_background,
)

from .helpers import make_song


class CollapseBlockWhitespaceTests(SimpleTestCase):
    def test_removes_space_around_blocks_and_keeps_it_between_lines(self):
        html = '<div class="a">\n  <span>x</span>\n  <span>y</span>\n</div>\n\n<div>\n  <span>z</span>\n</div>'
        self.assertEqual(
            collapse_block_whitespace(html),
            '<div class="a"><span>x</span> <span>y</span></div><div><span>z</span></div>',
        )


class BuildIndexTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        make_song("pillow", "Send Me the Pillow", [("verse", "Send me the pillow that you dream on")])
        make_song("other", sections=[("verse", "Another song")])
        make_song("secret", sections=[("verse", "Hidden words")], visibility=Visibility.PRIVATE)

    def test_indexes_public_songs_and_replaces_the_old_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pagefind"
            out.mkdir()
            (out / "old-file.txt").write_text("from an earlier build")

            self.assertEqual(build_index(out), 2)

            entry = json.loads((out / "pagefind-entry.json").read_text())
            self.assertEqual(entry["languages"]["en-us"]["page_count"], 2)
            self.assertTrue((out / "pagefind-component-ui.js").exists())
            self.assertFalse((out / "old-file.txt").exists())
            # Only the index and its lock file are left: no half-built copies.
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), [".pagefind.lock", "pagefind"])
        # Nothing is written outside the output folder.
        self.assertFalse(Path("pagefind").exists())

    def test_a_failed_build_keeps_the_old_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "pagefind"
            out.mkdir()
            (out / "pagefind-entry.json").write_text("old")
            with mock.patch("apps.songs.search._write_index", side_effect=RuntimeError("boom")), \
                    self.assertRaises(RuntimeError):
                build_index(out)
            self.assertEqual((out / "pagefind-entry.json").read_text(), "old")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), [".pagefind.lock", "pagefind"])


    def test_cleans_up_a_build_that_was_killed(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".pagefind-new-abc123").mkdir()
            build_index(Path(tmp) / "pagefind")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), [".pagefind.lock", "pagefind"])


def fragments(index_dir):
    """The pages in a built index, as Pagefind stores them: {url: title}."""
    pages = {}
    for f in Path(index_dir, "fragment").iterdir():
        data = gzip.decompress(f.read_bytes())
        page = json.loads(data[data.index(b"{"):])
        pages[page["url"]] = page["meta"]["title"]
    return pages


class PrivateIndexTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alice = User.objects.create_user("alice")
        cls.bob = User.objects.create_user("bob")
        cls.boss = User.objects.create_user("boss", is_superuser=True)
        make_song("public", sections=[("verse", "For everyone")])
        for owner, slug in ((cls.alice, "alices"), (cls.bob, "bobs")):
            song = make_song(slug, "Same Title", visibility=Visibility.PRIVATE)
            song.owner = song.default_version.owner = owner
            song.save()
            song.default_version.save()

    def test_each_user_gets_the_private_songs_they_can_see(self):
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_PRIVATE_DIR=Path(tmp)):
            Path(tmp, "999").mkdir()  # a user who no longer needs one
            counts = build_private_indexes()
            self.assertEqual(counts, {self.alice.pk: 1, self.bob.pk: 1, self.boss.pk: 2})
            self.assertEqual(fragments(Path(tmp, str(self.alice.pk))), {"/songs/alices/": "Same Title"})
            # Titles are as the user sees them: the superuser sees both songs.
            self.assertEqual(fragments(Path(tmp, str(self.boss.pk))), {
                "/songs/alices/": "Same Title | Version (alice)",
                "/songs/bobs/": "Same Title | Version (bob)",
            })
            self.assertFalse(Path(tmp, "999").exists())

    def test_a_change_rebuilds_its_owners_and_the_superusers_indexes(self):
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_PRIVATE_DIR=Path(tmp)):
            self.assertEqual(set(build_private_indexes([self.alice.pk])), {self.alice.pk, self.boss.pk})
            self.assertFalse(Path(tmp, str(self.bob.pk)).exists())

    def test_a_user_with_no_private_songs_has_no_index(self):
        carol = get_user_model().objects.create_user("carol")
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_PRIVATE_DIR=Path(tmp)):
            Path(tmp, str(carol.pk)).mkdir()  # from when she had some
            self.assertEqual(build_private_indexes([carol.pk])[carol.pk], 0)
            self.assertFalse(Path(tmp, str(carol.pk)).exists())

    def test_the_search_box_merges_the_private_index_only_for_its_owner(self):
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_PRIVATE_DIR=Path(tmp)):
            Path(tmp, str(self.alice.pk)).mkdir()
            Path(tmp, str(self.alice.pk), "pagefind-entry.json").write_text("alice's")
            self.assertNotContains(self.client.get("/", HTTP_HOST="localhost"), "data-private-bundle-path")
            self.assertEqual(self.client.get("/pagefind-private/pagefind-entry.json",
                                             HTTP_HOST="localhost").status_code, 404)

            self.client.force_login(self.bob)
            self.assertNotContains(self.client.get("/", HTTP_HOST="localhost"), "data-private-bundle-path")
            self.assertEqual(self.client.get("/pagefind-private/pagefind-entry.json",
                                             HTTP_HOST="localhost").status_code, 404)

            self.client.force_login(self.alice)
            self.assertContains(self.client.get("/", HTTP_HOST="localhost"),
                                'data-private-bundle-path="/pagefind-private/"')
            response = self.client.get("/pagefind-private/pagefind-entry.json", HTTP_HOST="localhost")
            self.assertEqual(b"".join(response.streaming_content), b"alice's")
            self.assertEqual(response["Cache-Control"], "private, no-cache")
            # No way to reach another user's index from the URL.
            Path(tmp, str(self.bob.pk)).mkdir()
            Path(tmp, str(self.bob.pk), "pagefind-entry.json").write_text("bob's")
            for url in (f"/pagefind-private/../{self.bob.pk}/pagefind-entry.json",
                        f"/pagefind-private/..%2F{self.bob.pk}/pagefind-entry.json"):
                self.assertIn(self.client.get(url, HTTP_HOST="localhost").status_code, (400, 404))


class RebuildInBackgroundTests(SimpleTestCase):
    def test_starts_the_command_without_waiting(self):
        with mock.patch("apps.songs.search.subprocess.Popen") as popen:
            rebuild_in_background()
        args, kwargs = popen.call_args
        self.assertEqual(args[0][1:], [str(settings.BASE_DIR / "manage.py"), "build_search_index", "--verbosity", "0"])
        self.assertEqual(kwargs["env"]["DJANGO_SETTINGS_MODULE"], settings.SETTINGS_MODULE)
        popen.return_value.wait.assert_not_called()

    def test_names_whose_private_indexes_to_rebuild(self):
        with mock.patch("apps.songs.search.subprocess.Popen") as popen:
            rebuild_in_background({3, 1})
        self.assertEqual(popen.call_args[0][0][-3:], ["--private-for", "1", "3"])


class ServeIndexTests(TestCase):
    def test_serves_index_files_from_pagefind_dir(self):
        with tempfile.TemporaryDirectory() as tmp, self.settings(PAGEFIND_DIR=Path(tmp)):
            Path(tmp, "pagefind-entry.json").write_text('{"version": "x"}')
            response = self.client.get("/pagefind/pagefind-entry.json", HTTP_HOST="localhost")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(b"".join(response.streaming_content), b'{"version": "x"}')
            self.assertEqual(self.client.get("/pagefind/nope.js", HTTP_HOST="localhost").status_code, 404)


class SearchBoxTests(TestCase):
    def test_search_box_uses_our_script_and_knows_where_the_index_is(self):
        page = self.client.get("/", HTTP_HOST="localhost")
        self.assertContains(page, '<pagefind-searchbox data-bundle-path="/pagefind/" data-base-url="/">')
        self.assertContains(page, 'src="/static/js/search.js"')
        self.assertContains(page, '<link href="/pagefind/pagefind-component-ui.css" rel="stylesheet">')
        # Pagefind's own search box script empties the results on every keystroke.
        self.assertNotContains(page, "pagefind-component-ui.js")
