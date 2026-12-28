#!/usr/bin/env bash
# Sync dist/ to the web host. Dry run unless --go is given.
#
#   ./deploy.sh          # dry run: lists what would change, uploads nothing
#   ./deploy.sh --go     # upload (only after a person has read the dry run)
#   ./deploy.sh --backup # copy the live site down to ../site-backups/<timestamp>/
#
# Host settings come from the environment, or else from the bayou plugin's bayou_creds.py, which
# looks in the OS keyring and then ~/.claude/bayou-credentials.md:
#   CAMPAIGN_SITE_SSH_HOST     an ~/.ssh/config alias (carries HostName, Port, User, key)
#   CAMPAIGN_SITE_REMOTE_ROOT  web root on the host, e.g. public_html
# Never sync anything but dist/: the project folder around the site holds private files.
set -euo pipefail
cd "$(dirname "$0")"

# This file is a copy inside the site folder, so it has to find the plugin: a checkout, or else the
# most recently installed copy.
PLUGINS="$HOME/.claude/plugins"
for creds in "$PLUGINS/bayou/scripts/bayou_creds.py" \
             "$(ls -t "$PLUGINS"/cache/*/bayou/*/scripts/bayou_creds.py 2>/dev/null | head -1)"; do
  if [[ -f "$creds" ]]; then
    eval "$(python3 "$creds" env CAMPAIGN_SITE_SSH_HOST CAMPAIGN_SITE_REMOTE_ROOT 2>/dev/null)"
    break
  fi
done
HOST="${CAMPAIGN_SITE_SSH_HOST:-}"
REMOTE="${CAMPAIGN_SITE_REMOTE_ROOT:-}"
if [[ -z "$HOST" || -z "$REMOTE" ]]; then
  echo "Set CAMPAIGN_SITE_SSH_HOST and CAMPAIGN_SITE_REMOTE_ROOT: export them, or store each with bayou_creds.py set" >&2
  exit 2
fi

if [[ "${1:-}" == "--backup" ]]; then
  dest="../site-backups/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$dest"
  rsync -az "$HOST:$REMOTE/" "$dest/"
  echo "backed up $HOST:$REMOTE to $dest"
  exit 0
fi

python3 build.py
[[ -f dist/index.html ]] || { echo "dist/ is empty; build first" >&2; exit 2; }

# --delete is deliberately absent: files already on the host that the build doesn't
# produce (old pages people may still link to) stay put. Remove those by hand.
FLAGS=(-avz --itemize-changes --exclude ".DS_Store")
if [[ "${1:-}" == "--go" ]]; then
  rsync "${FLAGS[@]}" dist/ "$HOST:$REMOTE/"
else
  rsync -n "${FLAGS[@]}" dist/ "$HOST:$REMOTE/"
  echo
  echo "DRY RUN. Nothing was uploaded. Re-run with --go after reviewing the list above."
fi
