#!/usr/bin/env bash
#------------------------------------------------------------------------------
# Copies the server's database backups to this computer, so a copy survives
# if the server is lost. Run it from anywhere:
#
#   scripts/pull_backups.sh          # prod, using .env
#   scripts/pull_backups.sh --dev    # dev, using .env.dev
#
# The backups go to ~/lyrics-backups/prod (or dev), or to BACKUP_DIR if
# .env sets it. Backups the server has deleted are kept here.
#------------------------------------------------------------------------------

set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=".env" NAME="prod"
if [ "${1:-}" = "--dev" ]; then
  ENV_FILE=".env.dev" NAME="dev"
fi
. scripts/load_env.sh
load_env "$ENV_FILE" APP_ROOT

DEST="${BACKUP_DIR:-$HOME/lyrics-backups/$NAME}"
mkdir -p "$DEST"
rsync --recursive --times --compress --include='*.sqlite3' --exclude='*' \
  --rsh="ssh -p $DEPLOY_PORT" "$TARGET:$APP_ROOT/data/backups/" "$DEST/"

count="$(find "$DEST" -name '*.sqlite3' | wc -l | tr -d ' ')"
newest="$(find "$DEST" -name '*.sqlite3' | sort | tail -1)"
echo "$count backups in $DEST; newest: ${newest##*/}"
