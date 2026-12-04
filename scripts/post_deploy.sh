#!/usr/bin/env bash
#------------------------------------------------------------------------------
# Runs on the server after deploy_django.sh has copied the code. Do not run
# it on your own computer.
#
#   bash APP_ROOT/app/scripts/post_deploy.sh SERVICE [--no-restart]
#
# The folder layout (made by server_setup.sh):
#   APP_ROOT/app/        the code, copied by rsync
#   APP_ROOT/venv/       the Python environment, made by uv
#   APP_ROOT/env         settings and secrets, read by systemd and here
#   APP_ROOT/data/       the database and its backups
#
# It installs dependencies, backs up the database, migrates, imports the
# markdown, rebuilds the search index, collects static files, and reloads
# the gunicorn service SERVICE.
#------------------------------------------------------------------------------

set -euo pipefail

SERVICE="${1:?usage: post_deploy.sh SERVICE [--no-restart]}"
RESTART=1
if [ "${2:-}" = "--no-restart" ]; then
  RESTART=0
fi

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_ROOT="$(dirname "$APP_DIR")"
cd "$APP_DIR"
# rsync leaves this out, so the first deploy has to make it.
mkdir -p build/pagefind

# One deploy at a time.
exec 9>"$APP_ROOT/deploy.lock"
if ! flock --nonblock 9; then
  echo "another deploy is running" >&2
  exit 1
fi

# Settings and secrets, the same ones the service gets.
set -a
# shellcheck disable=SC1091
. "$APP_ROOT/env"
set +a

export PATH="$HOME/.local/bin:$PATH"
export UV_PROJECT_ENVIRONMENT="$APP_ROOT/venv"
PYTHON="$UV_PROJECT_ENVIRONMENT/bin/python"

step() { printf '\n== %s\n' "$1"; }

step "Installing dependencies"
uv sync --frozen --group prod --no-progress --quiet
# A new lock file or Python version needs a full restart; code changes
# only need a reload.
deps_hash="$(cat uv.lock .python-version | sha256sum | cut -d' ' -f1)"
old_hash="$(cat "$UV_PROJECT_ENVIRONMENT/.deployed-deps" 2>/dev/null || true)"

step "Backing up the database"
python3 scripts/backup_db.py "$DJANGO_DB_PATH" "$APP_ROOT/data/backups"

# The system checks run once, at the end, after the search index exists.
step "Migrating"
"$PYTHON" manage.py migrate --noinput --skip-checks

step "Importing songs"
"$PYTHON" manage.py import_hugo --skip-checks

step "Building the search index"
"$PYTHON" manage.py build_search_index

step "Collecting static files"
"$PYTHON" manage.py collectstatic --noinput --verbosity 0

step "Checking"
"$PYTHON" manage.py check --deploy --fail-level ERROR

if [ "$RESTART" = 0 ]; then
  step "Skipping the restart (--no-restart)"
elif [ "$deps_hash" != "$old_hash" ] || ! systemctl is-active --quiet "$SERVICE"; then
  step "Restarting $SERVICE"
  sudo --non-interactive systemctl restart "$SERVICE"
else
  # gunicorn starts new workers with the new code, then stops the old
  # ones, so no request is dropped.
  step "Reloading $SERVICE"
  sudo --non-interactive systemctl reload "$SERVICE"
fi
if [ "$RESTART" = 1 ]; then
  echo "$deps_hash" > "$UV_PROJECT_ENVIRONMENT/.deployed-deps"
fi
