# Server setup

How to set up the Debian server for the Django site. Dev and prod run on the same machine:

| | dev | prod |
|---|---|---|
| Domain | dev.lyrics.opmorgan.com | lyrics.opmorgan.com |
| Folder (`APP_ROOT`) | /srv/lyrics/dev | /srv/lyrics/prod |
| systemd service (`APP_SERVICE`) | lyrics-dev | lyrics |
| gunicorn port | 127.0.0.1:8002 | 127.0.0.1:8001 |
| Settings on your computer | .env.dev | .env |

Each copy has its own database, settings and Python environment:

```
/srv/lyrics/dev/
  app/      the code; deploy_django.sh replaces it on every deploy
  venv/     the Python environment, made by uv
  env       settings and secrets (made once by server_setup.sh; never deployed)
  data/     db.sqlite3 (the songs), and backups/ (nightly and before each deploy)
```

How a request flows: the browser talks https to **nginx**, which handles the certificate and passes the request to **gunicorn** on a local port. gunicorn runs a few Django processes. **systemd** starts gunicorn when the server boots and restarts it if it crashes. Static files (CSS, fonts) are served by Django itself, through WhiteNoise, which adds long cache headers and compression, and Django serves the search index at /pagefind/ (and each logged-in user's private index at /pagefind-private/), so nginx needs no extra setup for either.

Below, replace `USER` with the deploy user (`DEPLOY_USER` in `.env`). The steps are for dev. For prod, repeat them with the prod column of the table.

## 1. Settings on your computer

Add these to `.env.dev` (keep the existing `DEPLOY_USER` and `DEPLOY_HOST`):

```
APP_ROOT=/srv/lyrics/dev
APP_SERVICE=lyrics-dev
SITE_URL=https://dev.lyrics.opmorgan.com
```

## 2. Prepare the server

```bash
./deploy_django.sh --dev --setup
```

It copies `scripts/server_setup.sh` to the server and runs it there. It asks for your sudo password. It installs a few Debian packages, uv and Python 3.14, makes the folders, writes `/srv/lyrics/dev/env` with a new secret key, and adds a nightly database backup to your crontab. It is safe to run again.

### Email

Signing up sends an email to confirm the address, so the site needs an SMTP server to send through: your email provider's, or a sending service such as Postmark, Mailgun or Amazon SES. Add these lines to `/srv/lyrics/dev/env` on the server (plain `NAME=value`, no quotes):

```
DJANGO_EMAIL_HOST=smtp.example.com
DJANGO_EMAIL_USER=...
DJANGO_EMAIL_PASSWORD=...
DJANGO_EMAIL_FROM=lyrics@example.com
```

Port 587 with STARTTLS is assumed; add `DJANGO_EMAIL_PORT=...` for another. The site won't start without these four.

## 3. First deploy, without starting the site

```bash
./deploy_django.sh --dev --no-restart
```

This copies the code, makes the Python environment and creates an empty database. `--no-restart` is needed because the service doesn't exist yet. (For prod, copy dev's database first: see Prod below.)

## 4. The systemd service

On the server:

```bash
sudo nano /etc/systemd/system/lyrics-dev.service
```

```ini
[Unit]
Description=Lyrics site (dev)
After=network.target

[Service]
Type=notify
NotifyAccess=main
User=USER
Group=USER
WorkingDirectory=/srv/lyrics/dev/app
EnvironmentFile=/srv/lyrics/dev/env
ExecStart=/srv/lyrics/dev/venv/bin/gunicorn config.wsgi --bind 127.0.0.1:8002 --workers 3 --access-logfile -
ExecReload=/bin/kill -s HUP $MAINPID
KillMode=mixed
TimeoutStopSec=5
Restart=on-failure
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Line by line:

- `After=network.target`: start after networking is up.
- `Type=notify`, `NotifyAccess=main`: gunicorn tells systemd when it is ready to take requests, so `systemctl start` waits until the site really works.
- `User`, `Group`: run as the deploy user, who owns the files and the database. Never as root.
- `WorkingDirectory`: where gunicorn finds `config/wsgi.py`.
- `EnvironmentFile`: the settings from `server_setup.sh`, including `DJANGO_SETTINGS_MODULE=config.settings.prod`.
- `ExecStart`: gunicorn from the uv environment, serving `config.wsgi`, only on the local interface (the internet can't reach port 8002 directly), with 3 worker processes. `--access-logfile -` sends one line per request to the journal.
- `ExecReload`: `systemctl reload` sends gunicorn a HUP signal. gunicorn starts workers with the new code, then stops the old ones, so no request is dropped. Deploys use this.
- `KillMode=mixed`, `TimeoutStopSec=5`: on stop, let gunicorn shut down its workers itself, for up to 5 seconds.
- `Restart=on-failure`: start it again if it crashes.
- `PrivateTmp=true`: a private /tmp, so other services can't see its temporary files.
- `WantedBy=multi-user.target`: with `enable`, start it at boot.

Start it, and start it at every boot:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now lyrics-dev
systemctl status lyrics-dev
curl -s -H 'Host: dev.lyrics.opmorgan.com' http://127.0.0.1:8002/ | head
```

The curl needs the `Host` header because Django answers only to the names in `DJANGO_ALLOWED_HOSTS`.

Logs, including Python tracebacks: `journalctl -u lyrics-dev -n 50` (add `-f` to follow).

## 5. nginx and HTTPS

nginx already serves the Hugo site for this domain. Find its file and keep a copy, so you can switch back:

```bash
grep -rl dev.lyrics.opmorgan.com /etc/nginx/sites-enabled/
sudo cp /etc/nginx/sites-available/THAT_FILE ~/nginx-dev-hugo.bak
sudo nano /etc/nginx/sites-available/THAT_FILE
```

The server block should look like this:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name dev.lyrics.opmorgan.com;

    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8002;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

- `proxy_pass`: send every request to gunicorn. This replaces the `root` and `try_files` lines that served the Hugo files.
- `Host`: pass on the name the browser asked for. Django checks it against `DJANGO_ALLOWED_HOSTS`.
- `X-Forwarded-For`: the visitor's address. gunicorn only sees nginx's (127.0.0.1), so this is how Django knows it. allauth uses it (`ALLAUTH_TRUSTED_PROXY_COUNT`) to limit sign-ins, sign-ups and password resets per visitor.
- `X-Forwarded-Proto`: whether the visitor used https. Django trusts it (`SECURE_PROXY_SSL_HEADER`) to know a request was secure, which login forms and secure cookies need.
- `client_max_body_size`: the largest upload. The default, 1 MB, is too small for the PDFs a later feature will take.

If certbot has already set up HTTPS for this domain, the file also has `listen 443 ssl`, `ssl_certificate` and similar lines marked `# managed by Certbot`, and a second server block that redirects http to https. Keep all of those; change only the `location /` part. If not, run certbot after the next step.

Check and load it:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

HTTPS, if the domain doesn't have it yet:

```bash
sudo certbot --nginx -d dev.lyrics.opmorgan.com
```

Choose the redirect option, so http goes to https. certbot renews the certificate by itself (`systemctl list-timers | grep certbot`).

Open https://dev.lyrics.opmorgan.com. To go back to Hugo, copy the backup over the file and reload nginx.

## 6. Let deploys reload the service

Deploys run `sudo systemctl reload lyrics-dev` (or `restart`) without a password. Allow exactly those commands:

```bash
sudo visudo -f /etc/sudoers.d/lyrics-deploy
```

```
USER ALL=(root) NOPASSWD: /usr/bin/systemctl reload lyrics-dev, /usr/bin/systemctl restart lyrics-dev, /usr/bin/systemctl reload lyrics, /usr/bin/systemctl restart lyrics
```

It reads: USER, on any host, may run these exact commands as root without a password. Nothing else changes; other sudo commands still ask. Always edit sudoers with `visudo`: it checks the syntax before saving, and a broken sudoers file locks you out of sudo.

Check it (it should print nothing and ask for nothing):

```bash
sudo -n systemctl reload lyrics-dev
```

## 7. Deploy

```bash
./deploy_django.sh --dev
```

From now on this is the only step. It ends by loading the site's front page.

## An admin account

For /admin/, on the server:

```bash
cd /srv/lyrics/dev/app
set -a; . /srv/lyrics/dev/env; set +a
/srv/lyrics/dev/venv/bin/python manage.py createsuperuser
```

## Prod

The same steps with the prod column: `.env` gets `APP_ROOT=/srv/lyrics/prod`, `APP_SERVICE=lyrics` and `SITE_URL=https://lyrics.opmorgan.com`, and the service file is `lyrics.service` on port 8001. A prod deploy needs a clean working tree and asks before it starts.

Prod starts with a copy of dev's database, so it has the songs, collections and your admin account. Between step 2 (`./deploy_django.sh --setup`) and step 3 (`./deploy_django.sh --no-restart`), on the server:

```bash
python3 /srv/lyrics/dev/app/scripts/backup_db.py /srv/lyrics/dev/data/db.sqlite3 /tmp/lyrics-seed
cp /tmp/lyrics-seed/db-*.sqlite3 /srv/lyrics/prod/data/db.sqlite3
rm -r /tmp/lyrics-seed
```

`backup_db.py` makes a consistent copy even while dev is running; copying `db.sqlite3` itself could catch it halfway through a write. After this the two databases are separate: edit songs on prod, and use dev to try out code.

## Backups

Each database is backed up into `data/backups/` before every deploy, and every night at 3:17 by the cron job `server_setup.sh` added (`crontab -l` shows it; its output goes to `data/backups/backup.log`). A backup is skipped when nothing changed, and the last 90 are kept.

Those copies are on the same server, so also pull them to your computer:

```bash
scripts/pull_backups.sh          # prod, into ~/lyrics-backups/prod
scripts/pull_backups.sh --dev    # dev, into ~/lyrics-backups/dev
```

To set a different folder, add `BACKUP_DIR=...` to `.env` or `.env.dev`. Backups the server has deleted are kept on your computer.

To pull prod's backups every day at noon, run `crontab -e` on your Mac and add (with your own path to the repository):

```
0 12 * * * /Users/YOU/proj/lyrics-site/scripts/pull_backups.sh >> /tmp/lyrics-pull.log 2>&1
```

It runs only while your Mac is awake, and it needs ssh to work without a password prompt: a key without a passphrase, or one macOS keeps in its keychain (`UseKeychain yes` in `~/.ssh/config`).

To restore a backup, see Troubleshooting.

## Upgrading a server set up before songs moved to the database

Dev was set up when deploys imported the songs from markdown. To bring it up to date:

1. `./deploy_django.sh --dev --setup`, to add the nightly backup.
2. `./deploy_django.sh --dev`. Its migrations remove the link between each song and its markdown file; the songs themselves stay.
3. On the server, delete the old copy of the search index that used to be a static file: `rm -r /srv/lyrics/dev/app/staticfiles/pagefind`.

Then, for sign-up and the song editor: add the email settings to `/srv/lyrics/dev/env` (see Email under step 2) before the next deploy. Staff accounts, such as the one from `createsuperuser`, sign in without a confirmed email address, so they don't need one at all; other accounts confirm theirs before their first sign-in.

## Troubleshooting

- **502 Bad Gateway**: nginx can't reach gunicorn. `systemctl status lyrics-dev` and `journalctl -u lyrics-dev -n 50`.
- **400 Bad Request**: the domain isn't in `DJANGO_ALLOWED_HOSTS` in `/srv/lyrics/dev/env`. After editing that file, `sudo systemctl restart lyrics-dev`.
- **`systemctl start` hangs, then fails**: if the journal shows gunicorn running, `Type=notify` isn't working; change it to `Type=exec`.
- **What is deployed?** `cat /srv/lyrics/dev/app/build/REVISION`.
- **Restore a backup**: `sudo systemctl stop lyrics-dev`, copy a file from `data/backups/` over `data/db.sqlite3`, delete `db.sqlite3-wal` and `db.sqlite3-shm` if present, then `sudo systemctl start lyrics-dev`. Then rebuild search with `./deploy_django.sh --dev`, or on the server `/srv/lyrics/dev/venv/bin/python manage.py build_search_index` (after loading the env file, as in An admin account).
- **Search doesn't find a change**: the index rebuilds a few seconds after a save. If a build failed, `journalctl -u lyrics-dev` shows why.
