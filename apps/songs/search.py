"""Build the Pagefind search index from the rendered Django pages.

Like the Hugo site, only song pages are indexed: Pagefind indexes the part
of each page marked data-pagefind-body, and only song pages have one.
Private songs are never indexed.

The pagefind Python package bundles the Pagefind binary, so this needs no
Node.js.
"""

import asyncio
import re
import shutil
from pathlib import Path

from django.conf import settings
from django.test import RequestFactory, override_settings
from django.urls import resolve
from pagefind.index import IndexConfig, PagefindIndex

from .models import Song


def render_page(url):
    """Render a URL through its view, as a browser would get it."""
    request = RequestFactory().get(url)
    match = resolve(url)
    response = match.func(request, *match.args, **match.kwargs)
    if response.status_code != 200:
        raise RuntimeError(f"{url} returned {response.status_code}")
    return response.content.decode()


# Whitespace next to a block-level tag. Hugo's minifier removes it, and
# Pagefind then puts a period between the sections of a song in search
# excerpts ("...top of the world. If you don't like..."). Removing it here
# gives the same excerpts as the Hugo site.
BLOCK_TAG_SPACE_RE = re.compile(
    r"\s*(</?(?:html|head|body|header|main|footer|nav|section|div|p|h[1-6]|ul|ol|li)\b[^>]*>)\s*"
)


def collapse_block_whitespace(html):
    return re.sub(r"\s+", " ", BLOCK_TAG_SPACE_RE.sub(r"\1", html))


# Pages are rendered with plain static file URLs. The server's manifest
# storage can't make URLs until collectstatic has run, and collectstatic
# runs after this, since it copies the index. The index ignores the URLs.
PLAIN_STATIC_STORAGE = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}


def pages_to_index():
    """(url, html) for every page that goes in the index."""
    with override_settings(STORAGES={**settings.STORAGES, "staticfiles": PLAIN_STATIC_STORAGE}):
        return [
            (song.get_absolute_url(), collapse_block_whitespace(render_page(song.get_absolute_url())))
            for song in Song.objects.public().order_by("slug")
        ]


def clear_directory(path):
    """Delete everything in path except dotfiles (such as .gitignore)."""
    for child in path.iterdir():
        if child.name.startswith("."):
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()


async def _write_index(pages, output_dir):
    # The index writes its files to output_path when the `async with` block
    # ends. (Calling write_files() as well would write them twice, and
    # without output_path the exit writes to ./pagefind.)
    config = IndexConfig(force_language="en-us", output_path=str(output_dir))
    async with PagefindIndex(config) as index:
        for url, html in pages:
            await index.add_html_file(content=html, url=url)


def build_index(output_dir):
    """Write a fresh index to output_dir. Returns the number of pages indexed."""
    output_dir = Path(output_dir)
    pages = pages_to_index()
    output_dir.mkdir(parents=True, exist_ok=True)
    clear_directory(output_dir)
    asyncio.run(_write_index(pages, output_dir))
    return len(pages)
