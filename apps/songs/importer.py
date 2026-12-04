"""Sync the database from the markdown in content/.

The markdown is the source of truth. The import:
- creates and updates a Song for each content/songs/*.md, keyed by slug
  (the file name), and deletes imported songs whose file is gone;
- creates and updates a Collection for each content/tags/<slug>/_index.md,
  and sets its items from the songs' `tags`;
- never touches songs or collections without a source_path (made on the
  website).

It reads and checks every file first. If any file has a problem, it raises
ContentError with every problem and writes nothing.
"""

import datetime
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.songbooks.models import Collection, CollectionItem

from .models import LyricVersion, Section, Song, Visibility
from .song_format import parse_lyrics

FRONT_MATTER_RE = re.compile(r"\A---[ \t]*\n(?P<front>.*?)\n---[ \t]*(?:\n|\Z)(?P<body>.*)\Z", re.S)

# Front matter key -> LyricVersion field.
VERSION_FIELDS = {
    "source": "source",
    "as performed by": "performed_by",
    "added by": "added_by",
    "notes": "notes",
}


class ContentError(Exception):
    def __init__(self, problems):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class ParsedSong:
    path: Path
    slug: str
    title: str
    draft: bool
    date: datetime.datetime
    tags: list
    version_fields: dict
    sections: list


@dataclass
class ParsedCollection:
    path: Path
    slug: str
    name: str
    description: str


@dataclass
class ImportResult:
    created: list = field(default_factory=list)
    updated: list = field(default_factory=list)
    deleted: list = field(default_factory=list)
    collections: list = field(default_factory=list)


def read_markdown(path, problems, display):
    """Return (front matter dict, body, first body line) or None after adding a problem."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        problems.append(f"{display}:1: cannot read file: {exc}")
        return None
    m = FRONT_MATTER_RE.match(text)
    if not m:
        problems.append(f"{display}:1: missing YAML front matter (--- ... ---)")
        return None
    try:
        front = yaml.safe_load(m.group("front")) or {}
    except yaml.YAMLError as exc:
        problems.append(f"{display}:1: front matter is not valid YAML: {exc}")
        return None
    if not isinstance(front, dict):
        problems.append(f"{display}:1: front matter must be a mapping of keys to values")
        return None
    first_body_line = text[: m.start("body")].count("\n") + 1
    return front, m.group("body"), first_body_line


def to_datetime(value):
    if isinstance(value, datetime.datetime):
        dt = value
    elif isinstance(value, datetime.date):
        dt = datetime.datetime.combine(value, datetime.time())
    elif isinstance(value, str):
        dt = datetime.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    else:
        raise ValueError(f"not a date: {value!r}")
    return dt if timezone.is_aware(dt) else timezone.make_aware(dt)


def git_author_dates(content_dir, repo_root):
    """Map each file under content_dir (as a path relative to repo_root) to
    the author date of the last commit that changed it.

    Hugo uses the same date (enableGitInfo) for a page's Lastmod. Returns
    an empty dict if git or the repository is missing.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_root), "-c", "core.quotePath=false",
             "log", "--format=%x00%aI", "--name-only",
             "--", str(Path(content_dir).relative_to(repo_root))],
            capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, ValueError, subprocess.CalledProcessError):
        return {}
    dates = {}
    # Each commit is "\0<date>\n\n<path>\n<path>...", newest first.
    for commit in out.split("\0")[1:]:
        date, _, paths = commit.partition("\n")
        for path in filter(None, paths.splitlines()):
            dates.setdefault(path, datetime.datetime.fromisoformat(date))
    return dates


def read_dates_file(path):
    """Read a dates file written by the content_dates command."""
    with open(path, encoding="utf-8") as f:
        return {p: datetime.datetime.fromisoformat(d) for p, d in json.load(f).items()}


def parse_collections(content_dir, problems, display_root):
    collections = []
    for path in sorted((content_dir / "tags").glob("*/_index.md")):
        display = path.relative_to(display_root)
        read = read_markdown(path, problems, display)
        if read is None:
            continue
        front, body, _ = read
        name = front.get("title")
        if not isinstance(name, str) or not name.strip():
            problems.append(f"{display}:1: missing 'title'")
            continue
        collections.append(ParsedCollection(path, path.parent.name, name.strip(), body.strip()))
    return collections


def parse_songs(content_dir, tag_slugs, problems, display_root):
    songs = []
    for path in sorted((content_dir / "songs").glob("*.md")):
        if path.name == "_index.md":
            continue
        display = path.relative_to(display_root)
        read = read_markdown(path, problems, display)
        if read is None:
            continue
        front, body, first_body_line = read
        before = len(problems)

        title = front.get("title")
        if not isinstance(title, str) or not title.strip():
            problems.append(f"{display}:1: missing 'title'")
        draft = front.get("draft", False)
        if not isinstance(draft, bool):
            problems.append(f"{display}:1: 'draft' must be true or false")
        date = None
        try:
            date = to_datetime(front.get("date"))
        except ValueError as exc:
            problems.append(f"{display}:1: 'date': {exc}")
        tags = front.get("tags") or []
        if not isinstance(tags, list):
            problems.append(f"{display}:1: 'tags' must be a list")
            tags = []
        for tag in tags:
            if tag not in tag_slugs:
                problems.append(f"{display}:1: tag {tag!r} has no content/tags/{tag}/_index.md")

        sections, errors = parse_lyrics(body, first_line=first_body_line)
        problems.extend(f"{display}:{e.line}: {e.message}" for e in errors)

        if len(problems) == before:
            songs.append(ParsedSong(
                path=path,
                slug=path.stem,
                title=title.strip(),
                draft=draft,
                date=date,
                tags=tags,
                version_fields={f: str(front.get(k) or "") for k, f in VERSION_FIELDS.items()},
                sections=sections,
            ))
    return songs


def import_content(content_dir, owner_username, repo_root, dates=None):
    """Sync the database from content_dir. Returns an ImportResult.

    dates maps repo-relative paths to last-changed datetimes (see
    git_author_dates); it is read from git when None. A server without the
    repository gets it from a dates file instead.
    """
    content_dir = Path(content_dir)
    repo_root = Path(repo_root)
    if dates is None:
        dates = git_author_dates(content_dir, repo_root)
    problems = []
    parsed_collections = parse_collections(content_dir, problems, repo_root)
    parsed_songs = parse_songs(content_dir, {c.slug for c in parsed_collections}, problems, repo_root)

    slugs = [s.slug for s in parsed_songs]
    for song in Song.objects.filter(slug__in=slugs, source_path=""):
        problems.append(f"{content_dir / 'songs' / song.slug}.md:1: a song made on the website "
                        f"already uses the slug {song.slug!r}")
    if problems:
        raise ContentError(problems)

    result = ImportResult()
    with transaction.atomic():
        owner, created = get_user_model().objects.get_or_create(username=owner_username)
        if created:
            owner.set_unusable_password()
            owner.save()

        songs_by_slug = {}
        for parsed in parsed_songs:
            source_path = str(parsed.path.relative_to(repo_root))
            song, was_created = Song.objects.update_or_create(
                slug=parsed.slug,
                defaults={
                    "title": parsed.title,
                    "owner": owner,
                    "visibility": Visibility.PRIVATE if parsed.draft else Visibility.PUBLIC,
                    "source_path": source_path,
                    "created": parsed.date,
                    "updated_at": dates.get(source_path) or parsed.date,
                },
            )
            version = song.default_version or song.versions.first()
            if version is None:
                version = LyricVersion(song=song)
            for name, value in parsed.version_fields.items():
                setattr(version, name, value)
            version.save()
            if song.default_version_id != version.id:
                song.default_version = version
                song.save(update_fields=["default_version"])

            version.sections.all().delete()
            Section.objects.bulk_create(
                Section(version=version, order=i, type=s.type, text="\n".join(s.lines), is_repeat=s.is_repeat)
                for i, s in enumerate(parsed.sections)
            )
            songs_by_slug[parsed.slug] = song
            (result.created if was_created else result.updated).append(parsed.slug)

        stale = Song.objects.exclude(source_path="").exclude(slug__in=slugs)
        result.deleted = sorted(stale.values_list("slug", flat=True))
        stale.delete()

        kept = []
        for parsed in parsed_collections:
            source_path = str(parsed.path.relative_to(repo_root))
            collection, _ = Collection.objects.update_or_create(
                owner=owner,
                slug=parsed.slug,
                defaults={
                    "name": parsed.name,
                    "description": parsed.description,
                    "visibility": Visibility.PUBLIC,
                    "source_path": source_path,
                    "updated_at": dates.get(source_path) or timezone.now(),
                },
            )
            # The markdown owns the items of an imported collection.
            collection.items.all().delete()
            members = sorted((s for s in parsed_songs if parsed.slug in s.tags), key=lambda s: s.title)
            CollectionItem.objects.bulk_create(
                CollectionItem(collection=collection, song=songs_by_slug[s.slug], order=i)
                for i, s in enumerate(members)
            )
            kept.append(collection.pk)
            result.collections.append(parsed.slug)
        Collection.objects.exclude(source_path="").exclude(pk__in=kept).delete()

    return result
