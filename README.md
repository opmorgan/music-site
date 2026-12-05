A site for song lyrics, built with Django.

The songs live in the database. Edit them in the admin at `/admin/`. Each copy of the site (your computer, dev, prod) has its own database. Deploys change the code, never the songs.

## Requirements

- [uv](https://docs.astral.sh/uv/) (`brew install uv`). It installs Python 3.14 and the dependencies itself.

## Running it on your computer

```bash
uv run python manage.py migrate
uv run python manage.py createsuperuser    # a login for /admin/
uv run python manage.py runserver          # http://localhost:8000
uv run python manage.py test
```

Sign-up emails are printed by `runserver` instead of being sent. A new local database has no songs. To work with a copy of the real ones, pull the server's backups (see Backups) and copy one over `db.sqlite3`:

```bash
scripts/pull_backups.sh --dev
cp ~/lyrics-backups/dev/db-YYYYMMDD-HHMMSS.sqlite3 db.sqlite3
uv run python manage.py migrate
uv run python manage.py build_search_index
```

## Editing songs

Anyone can sign up (`/accounts/signup/`) and add songs with the **+** in the menu. On a song's page, the **⋯** under the lyrics opens a menu with an edit link, for songs you own, and the collections you can add it to. The editor and the admin take lyrics in the same format. Staff can also edit the site's own songs and collections (those owned by the `site` account).

In the admin, open a song (or **Add song**). The **Lyrics** box takes the whole song as text, in stanzas separated by blank lines. A stanza with no header is a verse. A line with only `[type]` on it starts a section of that type; with no blank line before it, the section joins the stanza above, like the refrains here:

```
Send me the pillow that you dream on
Don't you know that I still care for you?
[refrain]
Send me the pillow that you dream on
So darling, I can dream on it, too

Each night while I'm sleeping oh, so lonely
I'll share your love in dreams that once were true
[refrain]
Send me the pillow that you dream on
Maybe time will let our dreams come true
```

- The section types are `verse`, `chorus`, `prechorus`, `postchorus` and `refrain`.
- Write out a `chorus`, `prechorus` or `postchorus` only once. To repeat it, write its header with no lines under it. The page shows the word "chorus" in its place.
- Use `refrain` for a part that comes back with words that change. Write out each refrain in full. Refrains look the same as choruses.
- HTML comments (`<!-- ... -->`) are ignored.

If the lyrics break a rule, the page says which line and saves nothing. The full rules are in `apps/songs/song_format.py`.

- **New songs start as private.** Set Visibility to Public to show one on the site.
- **Learn, Review and the featured list are collections.** Add a song to one at the bottom of its page, or open the collection under Collections.
- **Search updates by itself** a few seconds after you save.

## Deploying

```bash
./deploy_django.sh --dev   # dev.lyrics.opmorgan.com, settings from .env.dev
./deploy_django.sh         # lyrics.opmorgan.com, settings from .env; needs a clean tree
./deploy_django.sh --help  # all options
```

It runs the tests, rsyncs the files git knows about to the server, then runs `scripts/post_deploy.sh` there: database backup, migrations, static files, search index, and a reload. Setting up a server, including nginx and systemd, is in [docs/server-setup.md](docs/server-setup.md).

## Backups

The server backs up each database every night and before every deploy, into `/srv/lyrics/<dev|prod>/data/backups/`. It keeps the last 90 copies, and skips a copy when nothing changed. To keep copies off the server too, pull them to this computer:

```bash
scripts/pull_backups.sh          # prod, into ~/lyrics-backups/prod
scripts/pull_backups.sh --dev    # dev, into ~/lyrics-backups/dev
```

Run it every so often, or daily from cron (see [docs/server-setup.md](docs/server-setup.md#backups)). The database is the only copy of the songs, so this matters.
