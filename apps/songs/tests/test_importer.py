import datetime
import io
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase

from apps.songbooks.models import Collection
from apps.songs.importer import ContentError, import_content, song_files
from apps.songs.models import LyricVersion, Section, Song

SONG = """---
title: "{title}"
date: 2026-11-18T00:00:00-05:00
draft: {draft}
source: "https://example.com/{slug}"
as performed by: "Someone"
added by: ""
notes: ""
tags: {tags}
---

[verse]
First line of {slug}

[chorus]
Chorus of {slug}

[verse]
Second verse

[chorus]
"""


class ImporterTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.content = self.root / "content"
        (self.content / "songs").mkdir(parents=True)
        for slug, title in (("learn", "Songs to learn"), ("featured", "Featured songs")):
            (self.content / "tags" / slug).mkdir(parents=True)
            (self.content / "tags" / slug / "_index.md").write_text(f'---\ntitle: "{title}"\n---\n')

    def write_song(self, slug, title=None, draft="false", tags="[]", text=None):
        text = text or SONG.format(slug=slug, title=title or slug.title(), draft=draft, tags=tags)
        (self.content / "songs" / f"{slug}.md").write_text(text)

    def run_import(self):
        return import_content(self.content, "site", self.root)

    def test_creates_songs_sections_and_collections(self):
        self.write_song("pillow", "Pillow", tags="[learn]")
        self.write_song("hidden", draft="true")
        result = self.run_import()

        self.assertEqual(sorted(result.created), ["hidden", "pillow"])
        song = Song.objects.get(slug="pillow")
        self.assertEqual(song.title, "Pillow")
        self.assertEqual(song.visibility, "public")
        self.assertEqual(song.source_path, "content/songs/pillow.md")
        self.assertEqual(song.owner.username, "site")
        self.assertFalse(song.owner.has_usable_password())
        version = song.default_version
        self.assertEqual(version.source, "https://example.com/pillow")
        self.assertEqual(version.performed_by, "Someone")
        self.assertEqual(
            [(s.type, s.is_repeat, s.text) for s in version.sections.all()],
            [("verse", False, "First line of pillow"), ("chorus", False, "Chorus of pillow"),
             ("verse", False, "Second verse"), ("chorus", True, "")],
        )
        self.assertEqual(Song.objects.get(slug="hidden").visibility, "private")
        learn = Collection.objects.get(slug="learn")
        self.assertEqual(learn.name, "Songs to learn")
        self.assertEqual([i.song.slug for i in learn.items.all()], ["pillow"])
        self.assertFalse(Collection.objects.get(slug="featured").items.exists())

    def test_running_again_updates_in_place(self):
        self.write_song("pillow", tags="[learn]")
        self.run_import()
        song_id = Song.objects.get().pk

        self.write_song("pillow", title="New Title", tags="[featured]")
        result = self.run_import()

        self.assertEqual(result.updated, ["pillow"])
        song = Song.objects.get()
        self.assertEqual((song.pk, song.title), (song_id, "New Title"))
        self.assertEqual(LyricVersion.objects.count(), 1)
        self.assertEqual(Section.objects.count(), 4)
        self.assertFalse(Collection.objects.get(slug="learn").items.exists())
        self.assertTrue(Collection.objects.get(slug="featured").items.exists())

    def test_deletes_songs_whose_file_is_gone_but_not_website_songs(self):
        self.write_song("pillow")
        self.write_song("gone")
        self.run_import()
        owner = get_user_model().objects.get(username="site")
        Song.objects.create(title="Made on the website", slug="web", owner=owner)

        (self.content / "songs" / "gone.md").unlink()
        result = self.run_import()

        self.assertEqual(result.deleted, ["gone"])
        self.assertEqual(sorted(Song.objects.values_list("slug", flat=True)), ["pillow", "web"])

    def test_a_bad_file_stops_the_whole_import(self):
        self.write_song("good")
        self.write_song("bad", text='---\ntitle: "Bad"\ndate: 2026-11-18\ndraft: false\n---\n\n[verse]\n')
        with self.assertRaises(ContentError) as caught:
            self.run_import()
        self.assertEqual(caught.exception.problems, ["content/songs/bad.md:7: [verse] is empty"])
        self.assertFalse(Song.objects.exists())

    def test_front_matter_problems_point_at_their_line(self):
        self.write_song("bad", text='---\ntitle: "Bad"\ndate: nope\ndraft: "yes"\ntags: [nope]\n---\n\n[verse]\nx\n')
        self.write_song("broken", text='---\ntitle: "Broken\n---\n\n[verse]\nx\n')
        with self.assertRaises(ContentError) as caught:
            self.run_import()
        self.assertEqual(caught.exception.problems, [
            "content/songs/bad.md:4: 'draft' must be true or false, not 'yes'",
            "content/songs/bad.md:3: 'date': Invalid isoformat string: 'nope'",
            "content/songs/bad.md:5: tag 'nope' has no content/tags/nope/_index.md",
            "content/songs/broken.md:2: front matter is not valid YAML: found unexpected end of stream",
        ])

    def test_unknown_tag_is_a_problem(self):
        self.write_song("pillow", tags="[nope]")
        with self.assertRaises(ContentError) as caught:
            self.run_import()
        self.assertIn("tag 'nope' has no content/tags/nope/_index.md", caught.exception.problems[0])

    def test_slug_used_by_a_website_song_is_a_problem(self):
        owner = get_user_model().objects.create(username="someone")
        Song.objects.create(title="Mine", slug="pillow", owner=owner)
        self.write_song("pillow")
        with self.assertRaises(ContentError):
            self.run_import()

    def test_management_command_imports_the_real_content(self):
        call_command("import_hugo", stdout=io.StringIO())
        # Every song file is imported. (No song's details are checked here, so
        # editing a song never breaks this test.)
        files = song_files(settings.CONTENT_DIR / "songs")
        self.assertEqual(sorted(Song.objects.values_list("slug", flat=True)), sorted(f.stem for f in files))

        out = io.StringIO()
        call_command("import_hugo", stdout=out)
        self.assertIn(f"0 created, 0 updated, {Song.objects.count()} unchanged, 0 deleted; "
                      "collections changed: none", out.getvalue())

    def test_updated_at_changes_only_when_the_markdown_does(self):
        self.write_song("pillow", tags="[learn]")
        self.write_song("other", tags="[learn]")
        self.run_import()
        long_ago = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)
        Song.objects.update(updated_at=long_ago)
        Collection.objects.update(updated_at=long_ago)

        result = self.run_import()
        self.assertEqual((result.updated, sorted(result.unchanged)), ([], ["other", "pillow"]))
        self.assertEqual(result.collections_changed, [])
        self.assertFalse(Song.objects.exclude(updated_at=long_ago).exists())
        self.assertFalse(Collection.objects.exclude(updated_at=long_ago).exists())

        # A changed line of lyrics updates that song only.
        self.write_song("pillow", tags="[learn]",
                        text=SONG.format(slug="pillow", title="Pillow", draft="false", tags="[learn]")
                        .replace("Second verse", "Second verse, changed"))
        result = self.run_import()
        self.assertEqual(result.updated, ["pillow"])
        self.assertGreater(Song.objects.get(slug="pillow").updated_at, long_ago)
        self.assertEqual(Song.objects.get(slug="other").updated_at, long_ago)
        self.assertEqual(Collection.objects.get(slug="learn").updated_at, long_ago)

    def test_collection_updated_at_changes_when_its_songs_do(self):
        self.write_song("pillow", tags="[learn]")
        self.write_song("other", tags="[learn]")
        self.run_import()
        long_ago = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)
        Collection.objects.update(updated_at=long_ago)

        (self.content / "songs" / "other.md").unlink()
        result = self.run_import()

        self.assertEqual(result.collections_changed, ["learn"])
        learn = Collection.objects.get(slug="learn")
        self.assertGreater(learn.updated_at, long_ago)
        self.assertEqual([i.song.slug for i in learn.items.all()], ["pillow"])
        self.assertEqual(Collection.objects.get(slug="featured").updated_at, long_ago)


class AdminTests(TestCase):
    def test_imported_song_is_read_only_and_website_song_is_editable(self):
        call_command("import_hugo", stdout=io.StringIO())
        admin_user = get_user_model().objects.create_superuser("admin", password="x")
        web = Song.objects.create(title="Web", slug="web", owner=admin_user)
        self.client.force_login(admin_user)

        imported = Song.objects.exclude(source_path="").first()
        page = self.client.get(f"/admin/songs/song/{imported.pk}/change/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="_save"')
        version_page = self.client.get(f"/admin/songs/lyricversion/{imported.default_version.pk}/change/")
        self.assertNotContains(version_page, 'name="_save"')

        page = self.client.get(f"/admin/songs/song/{web.pk}/change/")
        self.assertContains(page, 'name="_save"')

        collection = Collection.objects.get(slug="learn")
        self.assertNotContains(self.client.get(f"/admin/songbooks/collection/{collection.pk}/change/"),
                               'name="_save"')
        for url in ("/admin/songs/song/", "/admin/songbooks/collection/"):
            self.assertContains(self.client.get(url), "Imported")


class SectionConstraintTests(TestCase):
    def setUp(self):
        owner = get_user_model().objects.create(username="u")
        song = Song.objects.create(title="S", slug="s", owner=owner)
        self.version = LyricVersion.objects.create(song=song)

    def test_only_one_written_chorus(self):
        Section.objects.create(version=self.version, order=0, type="chorus", text="a")
        Section.objects.create(version=self.version, order=1, type="chorus", is_repeat=True)
        with self.assertRaises(IntegrityError):
            Section.objects.create(version=self.version, order=2, type="chorus", text="b")

    def test_repeat_must_be_empty_and_repeatable(self):
        with self.assertRaises(IntegrityError):
            Section.objects.create(version=self.version, order=0, type="verse", is_repeat=True)
