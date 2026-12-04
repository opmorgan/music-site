# Django port plan

Started 2026-12-03. This file records the plan and the decisions made so far.

## Goal

1. Port the Hugo site to Django on a new `django` branch, made from `dev`. First, match the Hugo site exactly: the same look, URLs and search.
2. Then add the new features (see [Later features](#later-features)). Build the data model now so that they fit without large changes.

## Decisions

| Topic | Decision |
|---|---|
| Hosting | Your own server with nginx. gunicorn under systemd, with nginx as a reverse proxy. We will write a new deploy script together. |
| Source of truth | The markdown files in `content/songs/` on `dev`. Django imports them with a sync command that is safe to run again. |
| Lyrics format | The bracket format (done in commit `3558ed3`, see below). |
| Chorus rule | Each song writes out at most one chorus, one prechorus and one postchorus. An empty header repeats it. |
| Refrain | A separate section type, for repeated parts whose words change. Written out each time. Styled like a chorus. |
| Python tooling | uv (a lockfile, and it installs the right Python version on the server). |
| Database | SQLite in WAL mode. Move to Postgres only if needed. |
| Interactivity | Django templates, plus HTMX and small vanilla JS modules. No single-page-app framework. |

## Done: bracket lyrics format (on `dev`)

```
[verse]
Send me the pillow that you dream on
Don't you know that I still care for you?

[chorus]
Send me the pillow that you dream on
So darling, I can dream on it, too

[verse]
Each night while I'm sleeping oh, so lonely
...

[chorus]
```

- Types: verse, chorus, prechorus, postchorus, refrain.
- chorus, prechorus and postchorus are written out at most once. An empty header is a repeat, and it must come after the written-out section. It renders as `div.lyrics-block.chorus.repeat` containing the word "chorus".
- refrain is written out each time and cannot be empty. verse cannot be empty.
- Lyrics before the first header are an error. HTML comments are ignored. Blank lines inside a section are kept.
- The rules live in `scripts/song_format.py` (standard library only). `scripts/lint_songs.py` uses it, and the Django importer will use it too.
- Hugo renders the format with `layouts/partials/parse-lyrics.html` and `lyrics.html`.

## Hugo features to reproduce

| Hugo | Django |
|---|---|
| `/`, `/songs/`, `/songs/<slug>/`, `/tags/{featured,learn,review}/` | Same URLs and slugs |
| Home page: featured, learn and review groups, sorted by title | Home view with three collections |
| Song preview: the title, then the lyrics cut to 70 characters at a word boundary, with "..." | Custom template filter (Django's `truncatechars` cuts mid-word) |
| Footer "Last updated …" (newest git date of any page) | Newest `updated_at`. The importer sets it from `git log` |
| Menu `active` class | Context processor that checks the URL path |
| Pagefind search box | Pagefind index built from rendered public pages (Phase 3) |
| `lint_songs.py` | Kept for the markdown. Its rules also run as Django validation during import |
| `sitemap.xml` | `django.contrib.sitemaps` |
| RSS (`index.xml`) | Not linked from any page, and it now shows raw `[verse]` text. Leave it out unless needed |

Known quirk: the CSS never loads the fonts in `static/fonts/` (there's no `@font-face`). The site uses EB Garamond only on machines that have it installed. Copy this behaviour exactly for the port, then fix it as a separate change.

## Phase 0: Skeleton

```
pyproject.toml, uv.lock
manage.py
config/settings/{base,dev,prod}.py   # read values from .env / .env.dev
config/urls.py
apps/accounts/      # custom User model (create it before the first migration)
apps/songs/         # Song, LyricVersion, Section; views; import_hugo
apps/songbooks/     # Collection, CollectionItem (not "collections": that would hide Python's own module)
templates/          # base.html, partials/{header,footer,menu,song_preview,lyrics}.html
static/             # css/main.css, css/lyrics.css, fonts/, favicon.ico
content/            # stays: it is the source of truth
```

- Keep the Hugo files on the branch until parity is confirmed. Then remove `layouts/`, `themes/` and the Hugo build files in one commit.
- Move `song_format.py` into `apps/songs/`, or keep it in one place that both Django and `lint_songs.py` can import. The linter must keep working without the virtual environment.

## Phase 1: Data model and import

```
Song             title, slug, kind (song | instrumental), owner → User,
                 visibility (private | public), license, default_version → LyricVersion,
                 source_path (markdown file it came from; empty for songs made on the website),
                 created, updated_at
LyricVersion     song, label, source, performed_by, added_by, notes
Section          version, order, type (verse|chorus|prechorus|postchorus|refrain),
                 text, is_repeat
                 constraint: at most one non-repeat chorus/prechorus/postchorus per version
Collection       owner, name, slug, visibility, description
CollectionItem   collection, song, version (optional), order
```

- Song vs. LyricVersion supports different versions of the same song. Source and "as performed by" belong to a version.
- Sections are database rows. Learning mode and charts need them.
- featured, learn and review become collections that you own. The item order can later be the "priority".
- `owner`, `visibility` and `license` exist from the start, so multi-user features don't need a large migration.

`manage.py import_hugo content/songs`:
- Parses the front matter and the lyrics with `song_format.parse_lyrics`. It stops with `file:line` messages if a file breaks the rules.
- Creates and updates songs by slug, and deletes songs whose file is gone. It only touches songs with a `source_path`, so songs made on the website are safe.
- Maps `draft: true` to private, and `tags` to collection items.
- Sets `created` from `date` and `updated_at` from `git log -1 --format=%cI -- <file>`.
- Imported songs are read-only in the admin, because the next sync would overwrite any changes.

## Phase 2: Views, templates and static files

- Views: home, song list, song detail, collection (at `/tags/<slug>/`), and a 404 page.
- Turn the Hugo templates into Django templates with the same HTML structure and class names.
- Copy `main.css` and `lyrics.css` unchanged. Serve them with WhiteNoise, with fingerprinted file names in production.

## Phase 3: Search

- For parity: `manage.py build_search_index` renders each public song into a temp folder and runs `npx pagefind --site <tmp> --output-path static/pagefind`. The Pagefind search box stays the same.
- Later, once private songs exist, a static index would leak them. Switch to a database search endpoint (SQLite FTS5 or Postgres full-text) behind the same search box style.

## Phase 4: Check parity, then deploy

- Parity script: read every URL in Hugo's `sitemap.xml`. Fetch each page from `hugo server` and from `runserver`, and compare the normalized `<main>` HTML and the menu classes. Also compare Playwright screenshots at phone and desktop widths.
- Deploy script (replaces `deploy.sh`):
  1. Run `lint_songs.py`.
  2. Push or sync the code to the server.
  3. `uv sync`, `migrate`, `import_hugo`, `build_search_index`, `collectstatic`.
  4. Restart gunicorn.
  5. Use `--dev` for the dev host.
- Server setup: install uv, add a systemd unit for gunicorn, point nginx at gunicorn and at the static files.
- Deploy to the dev host first. Switch the main domain only after the parity check passes.

## Later features

| Feature | How it fits |
|---|---|
| Users, own collections, public library of public-domain songs | django-allauth. Filter querysets by `owner` and `visibility`. "Add to my collection" from public songs. Maybe accept donations. |
| Lyric variations | Several `LyricVersion` rows per song. Version switcher at `/songs/<slug>/v/<id>/`. |
| Mastery (lyrics, chords, melody) and priority (in learn, review) | `UserSong(user, song, version, mastery_lyrics, mastery_chords, mastery_melody, priority)`. learn/review can become a per-user status. |
| Links (Strum Machine, YouTube) | `Link(song, kind, url)` |
| Tunes (sheet music, chord charts, reference recordings) | `Attachment(song, file, kind)`. Songs with `kind = instrumental` and no lyrics. |
| Charts: chords by measure, letters or roman numerals | `Chart(song, key, meter)` → `ChartSection` → measures. Store chords as scale degree + quality, so letter names come from the key. Render both forms in `data-` attributes and switch them with CSS or a little JS. Instrumental tunes have only a chart. |
| Add lyrics from a website or a PDF | requests or pdfplumber → a cleaning step → bracket-format text → `parse_lyrics` → a preview form to check before saving. |
| Learning mode | One JS module, fed the sections with `json_script`. Familiarize: show the first line of each section, then tap to reveal the rest. Test: type the first letter of each word of the first lines, then the rest of each section, prompted by its first word. Results can be saved to `UserSong`. |

## Open items

- RSS: remove it, or render lyrics in it properly.
- Fonts: add `@font-face` rules for the files in `static/fonts/` (after parity).
- Lyric lines that are entirely in brackets (for example `[spoken]`) are read as section headers, so the linter rejects them. Choose a syntax for notes like that when one is needed.
