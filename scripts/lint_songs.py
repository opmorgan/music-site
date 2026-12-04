#!/usr/bin/env python3
"""Lint song files in content/songs/ with the importer's rules.

Prints one line per problem as file:line: message, then a summary. Exits 1
if there are problems, 0 otherwise. Reads files only; never the database.

Usage:
    uv run python scripts/lint_songs.py [PATH ...]

PATH may be a song file or a directory. With no PATH, checks content/songs/.
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from apps.songs.importer import parse_collections, parse_song, song_files  # noqa: E402


def collect_files(args):
    files = []
    for target in [Path(a) for a in args] or [settings.CONTENT_DIR / "songs"]:
        if target.is_dir():
            files.extend(song_files(target))
        elif target.is_file():
            files.append(target)
        else:
            sys.exit(f"lint_songs: no such file or directory: {target}")
    return files


def main(argv):
    files = collect_files(argv)
    problems = []
    tag_slugs = {c.slug for c in parse_collections(settings.CONTENT_DIR, problems, REPO_ROOT)}
    for path in files:
        path = path.resolve()
        shown = os.path.relpath(path)
        parse_song(path, tag_slugs, problems, path if shown.startswith("..") else shown)
    for problem in problems:
        print(problem)
    bad_files = len({p.split(":", 1)[0] for p in problems})
    print(f"{len(problems)} problem{'' if len(problems) == 1 else 's'} in {bad_files} of {len(files)} song files")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
