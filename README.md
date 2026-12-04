A site for song lyrics.

## Requirements
- [Hugo](https://gohugo.io) (extended)
- [Node.js](https://nodejs.org)

## Build and preview

```bash
hugo --cleanDestinationDir --minify
npx pagefind --site public --output-path static/pagefind
hugo server
```

or:
```bash
hugo --cleanDestinationDir --minify
npx pagefind --site public
npx serve public
```


## Django version (in progress)

The `django` branch ports the site to Django. See [docs/django-port-plan.md](docs/django-port-plan.md). It needs [uv](https://docs.astral.sh/uv/) (`brew install uv`).

```bash
uv run python manage.py migrate
uv run python manage.py import_hugo      # sync songs and collections from content/
uv run python manage.py build_search_index  # search index, into build/pagefind/
uv run python manage.py createsuperuser  # for /admin/
uv run python manage.py runserver
uv run python manage.py test
```

To check that the Django pages still match the Hugo pages, run `uv run python scripts/parity_check.py` after `import_hugo`. It needs Hugo, and it exits with 1 if any page differs.

`import_hugo` is safe to run again. It updates the database to match the markdown, and it deletes imported songs whose file is gone. If any file has a problem, it prints every problem and imports nothing. Imported songs are read-only in the admin: change the markdown, then import again.

### Deploying the Django version

```bash
./deploy_django.sh --dev   # dev.lyrics.opmorgan.com, settings from .env.dev
./deploy_django.sh         # lyrics.opmorgan.com, settings from .env; needs a clean tree
./deploy_django.sh --help  # all options
```

It lints, runs the tests, rsyncs the files git knows about to the server, then runs `scripts/post_deploy.sh` there (backup, migrate, import, search index, static files, reload). Setting up a server, including nginx and systemd, is in [docs/server-setup.md](docs/server-setup.md).

## Song format

Each file in `content/songs/` has YAML front matter, then the lyrics. A line with only `[type]` on it starts a section:

```
[verse]
Send me the pillow that you dream on
Don't you know that I still care for you?

[chorus]
Send me the pillow that you dream on
So darling, I can dream on it, too

[verse]
Each night while I'm sleeping oh, so lonely
I'll share your love in dreams that once were true

[chorus]
```

- The section types are `verse`, `chorus`, `prechorus`, `postchorus` and `refrain`.
- Write out a `chorus`, `prechorus` or `postchorus` only once. To repeat it, write its header with no lines under it. The page shows the word "chorus" in its place.
- Use `refrain` for a part that comes back with words that change. Write out each refrain in full. Refrains look the same as choruses.
- HTML comments (`<!-- ... -->`) are ignored.

The full rules are in `apps/songs/song_format.py`.

## Linting

Run the song linter from the project root:
```bash
uv run python scripts/lint_songs.py
```

It checks the front matter and the lyrics format of the files in `content/songs/`, with the same checks `import_hugo` makes. It prints one `file:line: message` per problem. It exits with 1 if it finds a problem.

## Deploy

Deploy with rsync (https://gohugo.io/host-and-deploy/deploy-with-rsync/)

First, add your public key to .ssh/authorized_keys:
```bash
ssh-copy-id -i ~/.ssh/id_ed25519.pub USER@SERVER
```

Test that you can access the server without entering a password:
```bash
ssh USER@SERVER
```

Give your user root ownership of the target folder:
```bash
sudo chown -R USER:USER /var/www/lyrics-site
ls -ld /var/www/lyrics-site
```

Finally, build the site locally and copy to the server with rsync:
```bash
set -a && source .env && set +a
hugo --cleanDestinationDir --minify
npx pagefind --site public
rsync -av --delete public/ "${DEPLOY_USER}@${DEPLOY_HOST}:${DEPLOY_PATH}/"
```

Or use the script:
```bash
./deploy.sh
```

(Make sure the nginx is set to serve the site from that folder)