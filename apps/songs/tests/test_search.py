import json
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from apps.songs.models import Visibility
from apps.songs.search import build_index, collapse_block_whitespace, rebuild_in_background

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


class RebuildInBackgroundTests(SimpleTestCase):
    def test_starts_the_command_without_waiting(self):
        with mock.patch("apps.songs.search.subprocess.Popen") as popen:
            rebuild_in_background()
        args, kwargs = popen.call_args
        self.assertEqual(args[0][1:], [str(settings.BASE_DIR / "manage.py"), "build_search_index", "--verbosity", "0"])
        self.assertEqual(kwargs["env"]["DJANGO_SETTINGS_MODULE"], settings.SETTINGS_MODULE)
        popen.return_value.wait.assert_not_called()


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
