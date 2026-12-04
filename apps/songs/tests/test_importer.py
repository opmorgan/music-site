import datetime
import io
import os
import subprocess
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase

from apps.songbooks.models import Collection
from apps.songs.importer import ContentError, git_author_dates, import_content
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
        self.assertTrue(Song.objects.filter(slug="pillow", visibility="public").exists())
        self.assertEqual(Song.objects.get(slug="pillow").default_version.sections.filter(is_repeat=True).count(), 3)

    def test_dates_come_from_the_dates_mapping_else_front_matter(self):
        self.write_song("pillow", tags="[learn]")
        self.write_song("other")
        changed = datetime.datetime(2026, 12, 1, 9, 30, tzinfo=datetime.timezone.utc)
        import_content(self.content, "site", self.root, {
            "content/songs/pillow.md": changed,
            "content/tags/learn/_index.md": changed,
        })
        self.assertEqual(Song.objects.get(slug="pillow").updated_at, changed)
        self.assertEqual(Song.objects.get(slug="other").updated_at.date(), datetime.date(2026, 11, 18))
        self.assertEqual(Collection.objects.get(slug="learn").updated_at, changed)

    def test_git_author_dates_gives_each_files_last_commit(self):
        def git(*args, date="2026-01-01T12:00:00+00:00"):
            env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
            subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t",
                            *args], check=True, capture_output=True, env=env)

        git("init", "-q")
        self.write_song("pillow")
        self.write_song("my song")
        git("add", ".")
        git("commit", "-qm", "first", date="2026-01-01T12:00:00+00:00")
        self.write_song("pillow", title="Changed")
        git("commit", "-qam", "second", date="2026-02-03T04:05:06-05:00")

        dates = git_author_dates(self.content, self.root)
        self.assertEqual(dates["content/songs/pillow.md"].isoformat(), "2026-02-03T04:05:06-05:00")
        self.assertEqual(dates["content/songs/my song.md"].isoformat(), "2026-01-01T12:00:00+00:00")
        self.assertIn("content/tags/learn/_index.md", dates)

    def test_git_author_dates_without_a_repository_is_empty(self):
        self.assertEqual(git_author_dates(self.content, self.root), {})


class DatesFileTests(TestCase):
    def test_import_with_a_dates_file_matches_import_from_git(self):
        call_command("import_hugo", stdout=io.StringIO())
        from_git = dict(Song.objects.values_list("slug", "updated_at"))

        with tempfile.TemporaryDirectory() as tmp:
            dates_file = Path(tmp) / "dates.json"
            call_command("content_dates", dates_file, stdout=io.StringIO())
            Song.objects.update(updated_at=datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc))
            call_command("import_hugo", "--dates-file", dates_file, stdout=io.StringIO())

        self.assertEqual(dict(Song.objects.values_list("slug", "updated_at")), from_git)


class AdminTests(TestCase):
    def test_imported_song_is_read_only_and_website_song_is_editable(self):
        call_command("import_hugo", stdout=io.StringIO())
        admin_user = get_user_model().objects.create_superuser("admin", password="x")
        web = Song.objects.create(title="Web", slug="web", owner=admin_user)
        self.client.force_login(admin_user)

        imported = Song.objects.get(slug="pillow")
        page = self.client.get(f"/admin/songs/song/{imported.pk}/change/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'name="_save"')
        version_page = self.client.get(f"/admin/songs/lyricversion/{imported.default_version.pk}/change/")
        self.assertNotContains(version_page, 'name="_save"')

        page = self.client.get(f"/admin/songs/song/{web.pk}/change/")
        self.assertContains(page, 'name="_save"')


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
