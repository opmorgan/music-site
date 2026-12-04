#!/usr/bin/env bash
#------------------------------------------------------------------------------
# Deploys the Django site to the server with rsync.
#
#   ./deploy_django.sh [--dev] [options]
#
#   --dev           deploy to dev (reads .env.dev instead of .env)
#   --setup         copy scripts/server_setup.sh to the server and run it
#   --dry-run       show what rsync would change, then stop
#   --no-restart    deploy, but don't restart the service (first deploy)
#   --allow-dirty   deploy uncommitted changes (always allowed for --dev)
#   --skip-tests    skip the local tests (the song linter still runs)
#   --yes           don't ask before deploying to prod
#
# Settings come from .env or .env.dev:
#   DEPLOY_USER, DEPLOY_HOST   ssh login
#   DEPLOY_PORT                ssh port (default 22)
#   APP_ROOT                   e.g. /srv/lyrics/prod
#   APP_SERVICE                systemd service, e.g. lyrics
#   SITE_URL                   e.g. https://lyrics.opmorgan.com
#
# Only files git knows about are sent (plus, for a dirty deploy, new files
# that .gitignore doesn't hide). The server then runs
# scripts/post_deploy.sh, which migrates, imports the songs, builds the
# search index and reloads the service.
#------------------------------------------------------------------------------

set -euo pipefail
cd "$(dirname "$0")"

ENV_FILE=".env"
SETUP=0 DRY_RUN=0 RESTART=1 ALLOW_DIRTY=0 TESTS=1 ASK=1
for arg in "$@"; do
  case "$arg" in
    --dev) ENV_FILE=".env.dev" ALLOW_DIRTY=1 ASK=0 ;;
    --setup) SETUP=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --no-restart) RESTART=0 ;;
    --allow-dirty) ALLOW_DIRTY=1 ;;
    --skip-tests) TESTS=0 ;;
    --yes) ASK=0 ;;
    -h|--help) sed -n '3,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

if [ ! -f "$ENV_FILE" ]; then
  echo "missing $ENV_FILE" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
. "./$ENV_FILE"
set +a
for var in DEPLOY_USER DEPLOY_HOST APP_ROOT APP_SERVICE SITE_URL; do
  if [ -z "${!var:-}" ]; then
    echo "$ENV_FILE needs $var (see the top of $0)" >&2
    exit 1
  fi
done
DEPLOY_PORT="${DEPLOY_PORT:-22}"
TARGET="$DEPLOY_USER@$DEPLOY_HOST"
DOMAIN="${SITE_URL#https://}"
DOMAIN="${DOMAIN#http://}"
DOMAIN="${DOMAIN%%/*}"

WORK="$(mktemp -d)"
cleanup() {
  ssh -o ControlPath="$WORK/ssh" -O exit "$TARGET" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT

# One ssh connection, shared by every ssh and rsync below.
SSH=(ssh -p "$DEPLOY_PORT" -o ControlMaster=auto -o ControlPath="$WORK/ssh" -o ControlPersist=60)

step() { printf '\n== %s\n' "$1"; }

if [ "$SETUP" = 1 ]; then
  step "Setting up $APP_ROOT on $DEPLOY_HOST for $DOMAIN"
  "${SSH[@]}" "$TARGET" "cat > /tmp/lyrics_server_setup.sh" < scripts/server_setup.sh
  "${SSH[@]}" -t "$TARGET" "bash /tmp/lyrics_server_setup.sh '$APP_ROOT' '$DOMAIN'; rm -f /tmp/lyrics_server_setup.sh"
  exit 0
fi

step "Checking the working tree"
if [ -n "$(git status --porcelain)" ]; then
  if [ "$ALLOW_DIRTY" = 0 ]; then
    git status --short
    echo "Uncommitted changes. Commit them, or pass --allow-dirty." >&2
    exit 1
  fi
  git status --short
  echo "(deploying uncommitted changes)"
fi
REVISION="$(git rev-parse --short HEAD)$( [ -n "$(git status --porcelain)" ] && echo "-dirty" || true )"
echo "$(git branch --show-current) @ $REVISION"

step "Linting songs"
python3 scripts/lint_songs.py

if [ "$TESTS" = 1 ]; then
  step "Running tests"
  uv run --quiet python manage.py test --verbosity 0
fi

step "Preparing files"
# Copy what git knows about to a staging folder, so stray local files
# (databases, .env, build output) can never reach the server.
STAGE="$WORK/stage"
mkdir "$STAGE"
list=(--cached)
if [ "$ALLOW_DIRTY" = 1 ]; then
  list+=(--others --exclude-standard)
fi
git ls-files -z "${list[@]}" \
  | while IFS= read -r -d '' f; do if [ -e "$f" ]; then printf '%s\0' "$f"; fi; done \
  | tar --null --files-from - -cf - | tar -xf - -C "$STAGE"
# The server has no git history, so send each song's last-commit date.
uv run --quiet python manage.py content_dates "$STAGE/build/content-dates.json" > /dev/null
echo "$REVISION $(date '+%Y-%m-%d %H:%M:%S %z')" > "$STAGE/build/REVISION"
echo "$(find "$STAGE" -type f | wc -l | tr -d ' ') files"

if [ "$ASK" = 1 ] && [ "$DRY_RUN" = 0 ]; then
  read -r -p "Deploy $REVISION to $SITE_URL? [y/N] " answer
  case "$answer" in [yY]*) ;; *) echo "Stopped."; exit 1 ;; esac
fi

step "Copying to $TARGET:$APP_ROOT/app/"
# --delete removes files you deleted, except the excluded ones, which the
# server makes itself. The list shows sent (<) and deleted files; the grep
# hides folders whose only change is their time.
rsync_args=(
  --recursive --links --times --perms --compress --delete
  --exclude=/build/pagefind/ --exclude=/staticfiles/ --exclude=__pycache__/
  --rsh="${SSH[*]}"
)
if [ "$DRY_RUN" = 1 ]; then
  rsync "${rsync_args[@]}" --dry-run --itemize-changes "$STAGE/" "$TARGET:$APP_ROOT/app/" | grep -v '^\.' || true
  echo "Dry run: nothing changed."
  exit 0
fi
rsync "${rsync_args[@]}" --itemize-changes "$STAGE/" "$TARGET:$APP_ROOT/app/" | grep -v '^\.' || true

step "Running post_deploy.sh on the server"
post_args=("$APP_SERVICE")
if [ "$RESTART" = 0 ]; then
  post_args+=(--no-restart)
fi
"${SSH[@]}" "$TARGET" bash "$APP_ROOT/app/scripts/post_deploy.sh" "${post_args[@]}"

if [ "$RESTART" = 1 ]; then
  step "Checking $SITE_URL"
  # A reload takes a moment; try for up to 10 seconds.
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    if curl --silent --fail --output /dev/null "$SITE_URL/"; then
      echo "OK: $SITE_URL is up ($REVISION)"
      exit 0
    fi
    sleep 1
  done
  echo "$SITE_URL did not answer. On the server: journalctl -u $APP_SERVICE -n 50" >&2
  exit 1
fi
echo "Deployed $REVISION without restarting $APP_SERVICE."
