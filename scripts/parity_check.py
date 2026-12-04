#!/usr/bin/env python3
"""Compare the Django pages with the Hugo pages, page by page.

Builds the Hugo site into a temporary folder, then renders each URL in
Hugo's sitemap.xml through Django (with the test client, against the
database in use; run `manage.py import_hugo` first). For each page it
compares:
- the <title>,
- the main menu (link text, URL and active/ancestor state),
- the <main> HTML, after normalizing whitespace and HTML entities.

Usage:
    uv run python scripts/parity_check.py [--show N] [--skip URL ...]

Exits 1 if any page differs.
"""

import argparse
import difflib
import html
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.test import Client  # noqa: E402

# Pages that Hugo makes by default and the Django site leaves out on purpose.
DEFAULT_SKIP = {"/categories/"}


def normalize_html(fragment):
    """One tag or text run per line, whitespace collapsed, entities decoded."""
    fragment = re.sub(r"<!--.*?-->", "", fragment, flags=re.S)
    fragment = re.sub(r"\s+", " ", fragment)
    parts = []
    for part in re.split(r"(<[^>]+>)", fragment):
        part = part.strip()
        if not part:
            continue
        if part.startswith("<"):
            # Sort attributes so their order does not matter.
            m = re.match(r"<(/?[\w-]+)(.*?)(/?)>$", part, re.S)
            if m:
                attrs = sorted(re.findall(r'[\w-]+(?:="[^"]*")?', m.group(2)))
                part = "<" + " ".join([m.group(1), *attrs]) + m.group(3) + ">"
        else:
            part = html.unescape(part)
        parts.append(part)
    return parts


def extract(page):
    title = re.search(r"<title>(.*?)</title>", page, re.S)
    main = re.search(r"<main>(.*?)</main>", page, re.S)
    nav = re.search(r"<nav>(.*?)</nav>", page, re.S)
    return {
        "title": [html.unescape(title.group(1).strip())] if title else [],
        "menu": normalize_html(nav.group(1)) if nav else [],
        "main": normalize_html(main.group(1)) if main else [],
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--show", type=int, default=20, help="diff lines to show per page")
    parser.add_argument("--skip", nargs="*", default=[], help="extra URLs to skip")
    args = parser.parse_args(argv)
    skip = DEFAULT_SKIP | set(args.skip)

    with tempfile.TemporaryDirectory() as out:
        subprocess.run(["hugo", "--quiet", "--destination", out], cwd=REPO_ROOT, check=True)
        out = Path(out)
        sitemap = (out / "sitemap.xml").read_text()
        urls = sorted(re.sub(r"^https?://[^/]+", "", u) for u in re.findall(r"<loc>(.*?)</loc>", sitemap))

        client = Client(HTTP_HOST="localhost")
        failed = 0
        for url in urls:
            if url in skip:
                print(f"skip  {url}")
                continue
            hugo_page = (out / url.lstrip("/") / "index.html").read_text()
            response = client.get(url)
            if response.status_code != 200:
                print(f"FAIL  {url}: Django returned {response.status_code}")
                failed += 1
                continue
            want, got = extract(hugo_page), extract(response.content.decode())
            diffs = [part for part in ("title", "menu", "main") if want[part] != got[part]]
            if not diffs:
                print(f"ok    {url}")
                continue
            failed += 1
            print(f"FAIL  {url}: {', '.join(diffs)} differ")
            for part in diffs:
                lines = [ln for ln in difflib.unified_diff(want[part], got[part], "hugo", "django", lineterm="", n=1)]
                for ln in lines[2 : 2 + args.show]:
                    print(f"        {ln[:160]}")

        # The footer date comes from git in both; compare it once.
        hugo_footer = re.search(r"<footer>(.*?)</footer>", (out / "index.html").read_text(), re.S).group(1)
        django_footer = re.search(r"<footer>(.*?)</footer>", client.get("/").content.decode(), re.S).group(1)
        footer_ok = normalize_html(hugo_footer) == normalize_html(django_footer)
        if footer_ok:
            print("ok    footer")
        else:
            print(f"FAIL  footer: hugo {normalize_html(hugo_footer)} != django {normalize_html(django_footer)}")

    checked = len([u for u in urls if u not in skip])
    print(f"\n{checked - failed} of {checked} pages match; footer {'matches' if footer_ok else 'differs'}")
    return 0 if failed == 0 and footer_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
