#!/usr/bin/env bash
#------------------------------------------------------------------------------
# Prepares a Debian server for one copy of the site (dev or prod). Run it on
# the server as the deploy user; it asks for your sudo password. It is safe
# to run again: it skips what is already done and never replaces the env
# file.
#
#   bash server_setup.sh APP_ROOT DOMAIN
#   bash server_setup.sh /srv/lyrics/dev dev.lyrics.opmorgan.com
#
# `./deploy_django.sh --setup [--dev]` copies it to the server and runs it.
#
# It does not touch nginx or systemd: docs/server-setup.md walks through
# those. It adds a nightly database backup to your crontab.
#------------------------------------------------------------------------------

set -euo pipefail

APP_ROOT="${1:?usage: server_setup.sh APP_ROOT DOMAIN}"
DOMAIN="${2:?usage: server_setup.sh APP_ROOT DOMAIN}"
UV_VERSION="0.13.12"
PYTHON_VERSION="3.14"
ME="$(id -un)"

step() { printf '\n== %s\n' "$1"; }

if [ "$(id -u)" = 0 ]; then
  echo "Run this as the deploy user, not root. It uses sudo when it needs to." >&2
  exit 1
fi

step "Debian packages"
# rsync receives deploys; cron runs the nightly backup; sqlite3 is for
# poking at the database by hand.
packages=(rsync curl cron sqlite3 certbot python3-certbot-nginx)
missing=()
for p in "${packages[@]}"; do
  dpkg-query --show --showformat='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" \
    || missing+=("$p")
done
if [ "${#missing[@]}" -gt 0 ]; then
  sudo apt-get update
  sudo apt-get install --yes "${missing[@]}"
else
  echo "already installed: ${packages[*]}"
fi

step "uv $UV_VERSION"
export PATH="$HOME/.local/bin:$PATH"
if command -v uv >/dev/null && [ "$(uv --version | cut -d' ' -f2)" = "$UV_VERSION" ]; then
  echo "already installed: $(command -v uv)"
else
  # Installs to ~/.local/bin and does not edit your shell profile.
  curl --proto '=https' --tlsv1.2 -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" \
    | env UV_NO_MODIFY_PATH=1 sh
fi

step "Python $PYTHON_VERSION (Debian has 3.13; uv keeps its own copy)"
uv python install "$PYTHON_VERSION"

step "Folders in $APP_ROOT"
if [ ! -d "$APP_ROOT" ]; then
  sudo mkdir -p "$APP_ROOT"
  sudo chown "$ME:$ME" "$APP_ROOT"
fi
mkdir -p "$APP_ROOT/app" "$APP_ROOT/data/backups"
ls -la "$APP_ROOT"

step "Settings file $APP_ROOT/env"
if [ -f "$APP_ROOT/env" ]; then
  echo "already exists; left alone"
else
  umask 077
  secret="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
  # Read by systemd (EnvironmentFile) and by post_deploy.sh, so keep it to
  # plain NAME=value lines: no quotes, no spaces.
  cat > "$APP_ROOT/env" <<EOF
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=$secret
DJANGO_ALLOWED_HOSTS=$DOMAIN
DJANGO_DB_PATH=$APP_ROOT/data/db.sqlite3
EOF
  echo "written (readable only by $ME)"
fi

step "Nightly database backup"
# Into APP_ROOT/data/backups, at 3:17 each night. backup_db.py keeps no
# copy when nothing changed. Pull the backups to your own computer with
# scripts/pull_backups.sh.
backup_job="17 3 * * * python3 $APP_ROOT/app/scripts/backup_db.py $APP_ROOT/data/db.sqlite3 $APP_ROOT/data/backups >> $APP_ROOT/data/backups/backup.log 2>&1"
if crontab -l 2>/dev/null | grep -qF "$APP_ROOT/data/backups"; then
  echo "already in your crontab"
else
  { crontab -l 2>/dev/null || true; echo "$backup_job"; } | crontab -
  echo "added to your crontab:"
fi
crontab -l | grep -F "$APP_ROOT/data/backups"

step "Done"
cat <<EOF
Next:
  1. On your computer: ./deploy_django.sh --no-restart  (add --dev for dev)
  2. Follow docs/server-setup.md for the systemd service, nginx and HTTPS.
EOF
