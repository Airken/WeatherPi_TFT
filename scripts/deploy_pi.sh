#!/bin/bash
# Deploy the current branch to the Pi and restart the service.
#
# One-time setup:
#   git remote add pi <user>@<pi-ip>:WeatherPi_TFT              # on the dev machine
#   ssh <user>@<pi-ip> 'git -C WeatherPi_TFT config receive.denyCurrentBranch updateInstead'
#   sudo cp weatherpi.service /etc/systemd/system/ && sudo systemctl enable --now weatherpi   # on the Pi
#
# Usage: scripts/deploy_pi.sh [remote]   (default remote: pi)
set -euo pipefail

REMOTE="${1:-pi}"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
URL="$(git remote get-url "$REMOTE")"
HOST="${URL%%:*}"

if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Uncommitted changes - commit them first." >&2
    exit 1
fi

# The Pi has BRANCH checked out; receive.denyCurrentBranch=updateInstead updates its working tree.
git push "$REMOTE" "$BRANCH:$BRANCH"
ssh "$HOST" "git -C WeatherPi_TFT checkout -q '$BRANCH' && sudo systemctl restart weatherpi && sleep 6 && systemctl is-active weatherpi && journalctl -u weatherpi -n 40 --no-pager | grep -E 'First frame|Traceback|Error' | tail -3"
