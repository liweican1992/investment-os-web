#!/usr/bin/env sh
# Bootstrap from a released tag.  Suitable for a public GitHub repository or
# for any environment that already has Git credentials for a private repository.
set -eu

REPO_URL=${INVESTMENT_OS_REPO_URL:-https://github.com/liweican1992/investment-os-web.git}
REF=${INVESTMENT_OS_REF:-v0.7.5}
APP_DIR=${INVESTMENT_OS_APP_DIR:-"$HOME/Applications/InvestmentOS"}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --repo) REPO_URL=$2; shift 2 ;;
    --ref) REF=$2; shift 2 ;;
    --app-dir) APP_DIR=$2; shift 2 ;;
    --help)
      echo "Usage: bootstrap.sh [--repo URL] [--ref TAG] [--app-dir PATH] [setup-local.py options]"
      exit 0
      ;;
    *) break ;;
  esac
done

if ! command -v git >/dev/null 2>&1; then
  echo "Git is required to download Investment OS." >&2
  exit 2
fi
if [ "$APP_DIR" = "/" ] || [ "$APP_DIR" = "$HOME" ]; then
  echo "Choose a dedicated --app-dir; refusing a system or home directory." >&2
  exit 3
fi
if [ -e "$APP_DIR" ]; then
  echo "Installation directory already exists: $APP_DIR" >&2
  echo "Choose an empty --app-dir; this installer never overwrites an existing checkout." >&2
  exit 3
fi

PARENT=$(dirname "$APP_DIR")
TEMP_DIR="$APP_DIR.installing.$$"
mkdir -p "$PARENT"
cleanup() {
  case "$TEMP_DIR" in
    "$APP_DIR".installing.*) [ ! -e "$TEMP_DIR" ] || rm -rf -- "$TEMP_DIR" ;;
    *) echo "Refusing to clean an unexpected temporary path." >&2; exit 4 ;;
  esac
}
trap cleanup EXIT HUP INT TERM
git clone --depth 1 --branch "$REF" "$REPO_URL" "$TEMP_DIR"
mv "$TEMP_DIR" "$APP_DIR"
trap - EXIT HUP INT TERM
exec python3 "$APP_DIR/scripts/setup-local.py" "$@"
