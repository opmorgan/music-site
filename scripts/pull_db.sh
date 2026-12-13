#!/usr/bin/env bash
#------------------------------------------------------------------------------
# Replaces the local database (db.sqlite3) with a fresh copy of the dev
# site's, so local development works with the same data. The dev site's
# database is the reference for development.
#
#   scripts/pull_db.sh
#
# Copies the live database on the server with scripts/backup_db.py (safe
# while the site runs) into a temporary folder there, downloads it, and
# removes the folder. The old local database is kept in
# ~/lyrics-backups/local (or in a "local" folder next to BACKUP_DIR, if
# .env.dev sets it). Then runs the local migrations, in case this branch
# has ones the server hasn't. A running `runserver` can stay up: it opens
# the database again for each request.
#------------------------------------------------------------------------------

set -euo pipefail
cd "$(dirname "$0")/.."

. scripts/load_env.sh
load_env .env.dev APP_ROOT

LOCAL_BACKUPS="$(dirname "${BACKUP_DIR:-$HOME/lyrics-backups/dev}")/local"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "== Copying the dev database on $DEPLOY_HOST"
# Prints the copy's path on the server.
remote="$(ssh -p "$DEPLOY_PORT" "$TARGET" "
  set -e
  dir=\$(mktemp -d)
  python3 '$APP_ROOT/app/scripts/backup_db.py' '$APP_ROOT/data/db.sqlite3' \"\$dir\" >/dev/null
  ls \"\$dir\"/*.sqlite3
")"
case "$remote" in
  /tmp/*.sqlite3) ;;
  *) echo "unexpected copy path from the server: $remote" >&2; exit 1 ;;
esac

echo "== Downloading"
rsync --times --compress --rsh="ssh -p $DEPLOY_PORT" "$TARGET:$remote" "$WORK/db.sqlite3"
ssh -p "$DEPLOY_PORT" "$TARGET" "rm -rf '$(dirname "$remote")'"

echo "== Replacing db.sqlite3"
if [ -f db.sqlite3 ]; then
  mkdir -p "$LOCAL_BACKUPS"
  kept="$LOCAL_BACKUPS/db-before-pull-$(date +%Y%m%d-%H%M%S).sqlite3"
  mv db.sqlite3 "$kept"
  echo "old local database kept at $kept"
fi
rm -f db.sqlite3-wal db.sqlite3-shm
mv "$WORK/db.sqlite3" db.sqlite3

echo "== Migrating"
uv run --quiet python manage.py migrate --noinput
