"""Build the Pagefind search index from the rendered Django pages.

Only song pages are indexed: Pagefind indexes the part of each page marked
data-pagefind-body, and only song pages have one. Private songs are never
indexed.

The index is rebuilt in the background after every change to a song
(rebuild_after_commit), and by `manage.py build_search_index` on every
deploy. It is served at /pagefind/ by serve_index, not as a static file:
WhiteNoise only serves files that existed when the server started.

The pagefind Python package bundles the Pagefind binary, so this needs no
Node.js.
"""

import asyncio
import fcntl
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.test import RequestFactory
from django.urls import resolve
from django.views.static import serve
from pagefind.index import IndexConfig, PagefindIndex

from .models import Song


def render_page(url):
    """Render a URL through its view, as a logged-out visitor would get it."""
    request = RequestFactory().get(url)
    request.user = AnonymousUser()
    match = resolve(url)
    response = match.func(request, *match.args, **match.kwargs)
    if response.status_code != 200:
        raise RuntimeError(f"{url} returned {response.status_code}")
    return response.content.decode()


# Whitespace next to a block-level tag. Without this, Pagefind puts a period
# between the sections of a song in search excerpts ("...top of the world.
# If you don't like...").
BLOCK_TAG_SPACE_RE = re.compile(
    r"\s*(</?(?:html|head|body|header|main|footer|nav|section|div|p|h[1-6]|ul|ol|li)\b[^>]*>)\s*"
)


def collapse_block_whitespace(html):
    return re.sub(r"\s+", " ", BLOCK_TAG_SPACE_RE.sub(r"\1", html))


def pages_to_index():
    """(url, html) for every page that goes in the index."""
    urls = [song.get_absolute_url() for song in Song.objects.public().order_by("slug")]
    return [(url, collapse_block_whitespace(render_page(url))) for url in urls]


async def _write_index(pages, output_dir):
    # The index writes its files to output_path when the `async with` block
    # ends. (Calling write_files() as well would write them twice, and
    # without output_path the exit writes to ./pagefind.)
    config = IndexConfig(force_language="en-us", output_path=str(output_dir))
    async with PagefindIndex(config) as index:
        for url, html in pages:
            await index.add_html_file(content=html, url=url)


def build_index(output_dir):
    """Write a fresh index to output_dir. Returns the number of pages indexed.

    The new index is written next to the old one, then swapped in, so
    searches keep working while it builds. A lock file makes two builds at
    once (from two server processes) take turns.
    """
    output_dir = Path(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with open(output_dir.parent / f".{output_dir.name}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Left behind if a build was killed (for example by a restart).
        for stale in output_dir.parent.glob(f".{output_dir.name}-new-*"):
            shutil.rmtree(stale, ignore_errors=True)
        pages = pages_to_index()
        new = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}-new-", dir=output_dir.parent))
        old = output_dir.with_name(f".{output_dir.name}-old")
        try:
            asyncio.run(_write_index(pages, new))
            shutil.rmtree(old, ignore_errors=True)
            if output_dir.exists():
                output_dir.rename(old)
            new.rename(output_dir)
        finally:
            shutil.rmtree(new, ignore_errors=True)
            shutil.rmtree(old, ignore_errors=True)
    return len(pages)


def rebuild_in_background():
    """Start `manage.py build_search_index` and return without waiting.

    Pagefind takes a few seconds, too long to keep someone waiting after
    they save. Its output goes where the server's does (the journal).
    """
    subprocess.Popen(
        [sys.executable, str(settings.BASE_DIR / "manage.py"), "build_search_index", "--verbosity", "0"],
        cwd=settings.BASE_DIR,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": settings.SETTINGS_MODULE},
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def rebuild_after_commit():
    """Rebuild the index once the current database transaction commits.

    Call it after changing a song, so search finds the change. (If the
    transaction rolls back, nothing happens.)
    """
    transaction.on_commit(rebuild_in_background)


def serve_index(request, path):
    """Serve a file of the search index, from /pagefind/."""
    return serve(request, path, document_root=settings.PAGEFIND_DIR)
