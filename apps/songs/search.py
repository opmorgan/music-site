"""Build the Pagefind search index from the rendered Django pages.

Only song pages are indexed: Pagefind indexes the part of each page marked
data-pagefind-body, and only song pages have one.

There are two kinds of index:

- The public index, of public songs, rendered as a logged-out visitor sees
  them. Served to everyone at /pagefind/ by serve_index.
- A private index for each user who can see private songs (their own, and
  every one for superusers), rendered as that user sees them. Served only to
  that user, at /pagefind-private/ by serve_private_index. The search box
  merges it into the public one (Pagefind's mergeIndex).

The indexes are rebuilt in the background after every change to a song
(rebuild_after_commit), and by `manage.py build_search_index` on every
deploy. They are served by Django, not as static files: WhiteNoise only
serves files that existed when the server started.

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
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.test import RequestFactory
from django.urls import resolve
from django.views.static import serve
from pagefind.index import IndexConfig, PagefindIndex

from .models import Song, Visibility


def render_page(url, user=None):
    """Render a URL through its view, as user (or a logged-out visitor) would get it."""
    request = RequestFactory().get(url)
    request.user = user or AnonymousUser()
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


def pages_to_index(user=None):
    """(url, html) for every page that goes in the public index, or in user's private one."""
    if user is None:
        songs = Song.objects.public()
    else:
        songs = Song.objects.visible_to(user).exclude(visibility=Visibility.PUBLIC)
    urls = [song.get_absolute_url() for song in songs.order_by("slug")]
    return [(url, collapse_block_whitespace(render_page(url, user))) for url in urls]


async def _write_index(pages, output_dir):
    # The index writes its files to output_path when the `async with` block
    # ends. (Calling write_files() as well would write them twice, and
    # without output_path the exit writes to ./pagefind.)
    config = IndexConfig(force_language="en-us", output_path=str(output_dir))
    async with PagefindIndex(config) as index:
        for url, html in pages:
            await index.add_html_file(content=html, url=url)


def build_index(output_dir, user=None):
    """Write a fresh index to output_dir: the public index, or user's
    private one. Returns the number of pages indexed. A private index with
    nothing in it is removed instead.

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
        pages = pages_to_index(user)
        if user is not None and not pages:
            shutil.rmtree(output_dir, ignore_errors=True)
            return 0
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


def private_index_dir(user_id):
    return settings.PAGEFIND_PRIVATE_DIR / str(user_id)


def users_with_private_index():
    """The users who may see private songs: superusers, owners of private
    songs, and users something is shared with (apps.songbooks Share)."""
    return get_user_model().objects.filter(
        Q(is_superuser=True) | Q(songs__visibility=Visibility.PRIVATE) | Q(shares__status="accepted")
    ).distinct()


def build_private_indexes(user_ids=None):
    """Rebuild the private indexes of the users in user_ids and of every
    superuser. With no user_ids, rebuild everyone's, and remove the indexes
    of users who no longer need one. Returns {user id: pages indexed}.
    """
    users = users_with_private_index()
    if user_ids is not None:
        users = get_user_model().objects.filter(Q(pk__in=user_ids) | Q(is_superuser=True))
    counts = {user.pk: build_index(private_index_dir(user.pk), user) for user in users}
    if user_ids is None and settings.PAGEFIND_PRIVATE_DIR.exists():
        for folder in settings.PAGEFIND_PRIVATE_DIR.iterdir():
            # Skip the lock files and half-built copies (".1.lock", ".1-new-...").
            if not folder.name.startswith(".") and folder.name not in {str(pk) for pk in counts}:
                shutil.rmtree(folder, ignore_errors=True)
    return counts


def rebuild_in_background(user_ids=None):
    """Start `manage.py build_search_index` and return without waiting.

    Pagefind takes a few seconds, too long to keep someone waiting after
    they save. Its output goes where the server's does (the journal).
    user_ids: whose private indexes to rebuild (and every superuser's);
    everyone's if None.
    """
    private = [] if user_ids is None else ["--private-for", *map(str, sorted(user_ids))]
    subprocess.Popen(
        [sys.executable, str(settings.BASE_DIR / "manage.py"), "build_search_index", "--verbosity", "0", *private],
        cwd=settings.BASE_DIR,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": settings.SETTINGS_MODULE},
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def rebuild_after_commit(user_ids=None):
    """Rebuild the indexes once the current database transaction commits.

    Call it after changing a song, so search finds the change, with the ids
    of the users whose private indexes it may change (its owners); None
    rebuilds everyone's. (If the transaction rolls back, nothing happens.)
    """
    transaction.on_commit(lambda: rebuild_in_background(user_ids))


def reset_private_index(user_id):
    """Remove a user's private index once the transaction commits, then
    rebuild it. Call it after changing which songs they may see: the old
    index is gone at once, even if the rebuild is slow or fails.
    """
    transaction.on_commit(lambda: shutil.rmtree(private_index_dir(user_id), ignore_errors=True))
    rebuild_after_commit({user_id})


def serve_index(request, path):
    """Serve a file of the search index, from /pagefind/."""
    return serve(request, path, document_root=settings.PAGEFIND_DIR)


def serve_private_index(request, path):
    """Serve a file of the logged-in user's private index, from /pagefind-private/.

    The URL names no user: each user gets their own index from it. Browsers
    must check with the server before using a cached copy, so a private
    index is never shown to someone else who logs in on the same browser.
    """
    if not request.user.is_authenticated:
        raise Http404
    response = serve(request, path, document_root=private_index_dir(request.user.pk))
    response["Cache-Control"] = "private, no-cache"
    return response
