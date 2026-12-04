# Sourced by deploy_django.sh and scripts/pull_backups.sh, from the
# repository root.
#
#   load_env FILE NAME...
#
# Reads FILE (.env or .env.dev: NAME=value lines), stops if any NAME is
# unset, and sets DEPLOY_PORT (default 22) and TARGET (user@host for ssh).
load_env() {
  local file="$1" var
  shift
  if [ ! -f "$file" ]; then
    echo "missing $file" >&2
    exit 1
  fi
  set -a
  # shellcheck disable=SC1090
  . "./$file"
  set +a
  for var in DEPLOY_USER DEPLOY_HOST "$@"; do
    if [ -z "${!var:-}" ]; then
      echo "$file needs $var (see the top of deploy_django.sh)" >&2
      exit 1
    fi
  done
  DEPLOY_PORT="${DEPLOY_PORT:-22}"
  TARGET="$DEPLOY_USER@$DEPLOY_HOST"
}
