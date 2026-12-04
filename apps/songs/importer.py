"""Sync the database from the markdown in content/.

The markdown is the source of truth. The import:
- creates and updates a Song for each content/songs/*.md, keyed by slug
  (the file name), and deletes imported songs whose file is gone;
- creates and updates a Collection for each content/tags/<slug>/_index.md,
  and sets its items from the songs' `tags`;
- never touches songs or collections without a source_path (made on the
  website).
- saves a song or collection only when its markdown changed, so its
  updated_at (auto_now) says when it last really changed.

It reads and checks every file first. If any file has a problem, it raises
ContentError with every problem and writes nothing.
"""

import datetime
import re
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
# A top-level "key:" line in the front matter, to report problems at the right line.
KEY_LINE_RE = re.compile(r"^(?P<key>[^\s#][^:\n]*?)\s*:", re.M)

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
    unchanged: list = field(default_factory=list)
    collections: list = field(default_factory=list)
    collections_changed: list = field(default_factory=list)


@dataclass
class Markdown:
    front: dict
    body: str
    body_line: int  # file line number of the first body line
    key_lines: dict  # front matter key -> file line number


def read_markdown(path, problems, display):
    """Return a Markdown, or None after adding a problem."""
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
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 2 if mark else 1  # the front matter starts on line 2
        problems.append(f"{display}:{line}: front matter is not valid YAML: {getattr(exc, 'problem', exc)}")
        return None
    if not isinstance(front, dict):
        problems.append(f"{display}:1: front matter must be a mapping of keys to values")
        return None
    key_lines = {
        k.group("key"): text.count("\n", 0, k.start()) + 1
        for k in KEY_LINE_RE.finditer(text, m.start("front"), m.end("front"))
    }
    return Markdown(front, m.group("body"), text.count("\n", 0, m.start("body")) + 1, key_lines)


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


def parse_collections(content_dir, problems, display_root):
    collections = []
    for path in sorted((content_dir / "tags").glob("*/_index.md")):
        display = path.relative_to(display_root)
        md = read_markdown(path, problems, display)
        if md is None:
            continue
        name = md.front.get("title")
        if not isinstance(name, str) or not name.strip():
            problems.append(f"{display}:{md.key_lines.get('title', 1)}: missing 'title'")
            continue
        collections.append(ParsedCollection(path, path.parent.name, name.strip(), md.body.strip()))
    return collections


def parse_song(path, tag_slugs, problems, display):
    """Read and check one song file. Returns a ParsedSong, or None after adding problems."""
    md = read_markdown(path, problems, display)
    if md is None:
        return None
    before = len(problems)

    def problem(key, message):
        problems.append(f"{display}:{md.key_lines.get(key, 1)}: {message}")

    title = md.front.get("title")
    if not isinstance(title, str) or not title.strip():
        problem("title", "missing 'title'")
    draft = md.front.get("draft", False)
    if not isinstance(draft, bool):
        problem("draft", f"'draft' must be true or false, not {draft!r}")
    date = None
    try:
        date = to_datetime(md.front.get("date"))
    except ValueError as exc:
        problem("date", f"'date': {exc}")
    tags = md.front.get("tags") or []
    if not isinstance(tags, list):
        problem("tags", f"'tags' must be a list, not {tags!r}")
        tags = []
    for tag in tags:
        if tag not in tag_slugs:
            problem("tags", f"tag {tag!r} has no content/tags/{tag}/_index.md")

    sections, errors = parse_lyrics(md.body, first_line=md.body_line)
    problems.extend(f"{display}:{e.line}: {e.message}" for e in errors)

    if len(problems) > before:
        return None
    return ParsedSong(
        path=path,
        slug=path.stem,
        title=title.strip(),
        draft=draft,
        date=date,
        tags=tags,
        version_fields={f: str(md.front.get(k) or "") for k, f in VERSION_FIELDS.items()},
        sections=sections,
    )


def song_files(songs_dir):
    return [p for p in sorted(songs_dir.glob("*.md")) if p.name != "_index.md"]


def parse_songs(content_dir, tag_slugs, problems, display_root):
    songs = (parse_song(p, tag_slugs, problems, p.relative_to(display_root)) for p in song_files(content_dir / "songs"))
    return [s for s in songs if s is not None]


def song_state(song):
    """What the markdown decides about an imported song, for comparing."""
    version = song.default_version
    return (
        song.title, song.owner_id, song.visibility, song.source_path, song.created,
        {f: getattr(version, f) for f in VERSION_FIELDS.values()} if version else None,
        [(s.type, s.text, s.is_repeat) for s in version.sections.all()] if version else None,
    )


def parsed_song_state(parsed, owner, source_path):
    return (
        parsed.title, owner.pk, Visibility.PRIVATE if parsed.draft else Visibility.PUBLIC,
        source_path, parsed.date, parsed.version_fields,
        [(s.type, "\n".join(s.lines), s.is_repeat) for s in parsed.sections],
    )


def import_content(content_dir, owner_username, repo_root):
    """Sync the database from content_dir. Returns an ImportResult.

    Only songs and collections whose markdown changed are saved, so their
    updated_at (auto_now) says when they last really changed.
    """
    content_dir = Path(content_dir)
    repo_root = Path(repo_root)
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

        existing = {
            s.slug: s for s in Song.objects.exclude(source_path="")
            .select_related("default_version").prefetch_related("default_version__sections")
        }
        # Taken before any song is deleted, so a collection that loses a
        # deleted song counts as changed.
        old_members = {
            c.slug: [i.song.slug for i in c.items.order_by("order").select_related("song")]
            for c in Collection.objects.filter(owner=owner).exclude(source_path="")
        }

        songs_by_slug = {}
        for parsed in parsed_songs:
            source_path = str(parsed.path.relative_to(repo_root))
            song = existing.get(parsed.slug)
            songs_by_slug[parsed.slug] = song
            if song is not None and song_state(song) == parsed_song_state(parsed, owner, source_path):
                result.unchanged.append(parsed.slug)
                continue

            if song is None:
                song = Song(slug=parsed.slug)
                result.created.append(parsed.slug)
            else:
                result.updated.append(parsed.slug)
            song.title = parsed.title
            song.owner = owner
            song.visibility = Visibility.PRIVATE if parsed.draft else Visibility.PUBLIC
            song.source_path = source_path
            song.created = parsed.date
            song.save()
            songs_by_slug[parsed.slug] = song

            version = song.default_version or song.versions.first() or LyricVersion(song=song)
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

        stale = Song.objects.exclude(source_path="").exclude(slug__in=slugs)
        result.deleted = sorted(stale.values_list("slug", flat=True))
        stale.delete()

        kept = []
        for parsed in parsed_collections:
            source_path = str(parsed.path.relative_to(repo_root))
            members = [s.slug for s in sorted((s for s in parsed_songs if parsed.slug in s.tags),
                                              key=lambda s: s.title)]
            collection = Collection.objects.filter(owner=owner, slug=parsed.slug).first()
            kept_fields = collection is not None and (
                collection.name, collection.description, collection.visibility, collection.source_path,
            ) == (parsed.name, parsed.description, Visibility.PUBLIC, source_path)
            if kept_fields and old_members.get(parsed.slug) == members:
                kept.append(collection.pk)
                continue

            collection = collection or Collection(owner=owner, slug=parsed.slug)
            collection.name = parsed.name
            collection.description = parsed.description
            collection.visibility = Visibility.PUBLIC
            collection.source_path = source_path
            collection.save()
            # The markdown owns the items of an imported collection.
            collection.items.all().delete()
            CollectionItem.objects.bulk_create(
                CollectionItem(collection=collection, song=songs_by_slug[slug], order=i)
                for i, slug in enumerate(members)
            )
            kept.append(collection.pk)
            result.collections_changed.append(parsed.slug)
        Collection.objects.exclude(source_path="").exclude(pk__in=kept).delete()
        result.collections = [c.slug for c in parsed_collections]

    return result
