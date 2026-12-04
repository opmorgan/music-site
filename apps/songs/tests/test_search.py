import io
import json
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.songs.models import Song
from apps.songs.search import build_index, collapse_block_whitespace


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
        call_command("import_hugo", stdout=io.StringIO())

    def test_indexes_every_public_song_and_keeps_dotfiles(self):
        with tempfile.TemporaryDirectory() as out:
            out = Path(out)
            (out / ".gitignore").write_text("*\n")
            (out / "old-file.txt").write_text("from an earlier build")

            count = build_index(out)

            self.assertEqual(count, Song.objects.public().count())
            entry = json.loads((out / "pagefind-entry.json").read_text())
            self.assertEqual(entry["languages"]["en-us"]["page_count"], count)
            self.assertTrue((out / "pagefind-component-ui.js").exists())
            self.assertTrue((out / ".gitignore").exists())
            self.assertFalse((out / "old-file.txt").exists())
        # Nothing is written outside the output folder.
        self.assertFalse(Path("pagefind").exists())

    def test_builds_before_collectstatic_with_the_servers_manifest_storage(self):
        manifest = {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as static_root, \
                self.settings(STORAGES={**settings.STORAGES, "staticfiles": manifest}, STATIC_ROOT=static_root):
            self.assertEqual(build_index(out), Song.objects.public().count())


class SearchBoxTests(TestCase):
    def test_search_box_uses_our_script_and_knows_where_the_index_is(self):
        page = self.client.get("/", HTTP_HOST="localhost")
        self.assertContains(page, '<pagefind-searchbox data-bundle-path="/static/pagefind/" data-base-url="/">')
        self.assertContains(page, 'src="/static/js/search.js"')
        # Pagefind's own search box script empties the results on every keystroke.
        self.assertNotContains(page, "pagefind-component-ui.js")
