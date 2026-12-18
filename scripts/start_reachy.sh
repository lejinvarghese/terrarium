#!/bin/bash
# Deploy the Reachy bridge to the robot, (re)start it, and watch its health.
# The bridge runs on the robot as the user service `reachy-bridge`; Terrarium
# reaches it at REACHY_BRIDGE_URL with REACHY_BRIDGE_TOKEN (both in .env).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT" || exit 1

set -a
[ -f .env ] && source .env
set +a

ROBOT_HOST="${REACHY_SSH_HOST:-pollen@reachy-mini.local}"
BRIDGE_URL="${REACHY_BRIDGE_URL:-http://reachy-mini.local:8770}"

echo "🤖 Deploying Reachy bridge to ${ROBOT_HOST}."
if rsync -a src/portals/reachy/__init__.py src/portals/reachy/emotions.py src/portals/reachy/local_voice.py src/portals/reachy/bridge.py src/portals/reachy/robot.py \
    "${ROBOT_HOST}:terrarium-reachy/src/portals/reachy/" \
    && ssh -o BatchMode=yes "$ROBOT_HOST" 'systemctl --user restart reachy-bridge'; then
    echo "✅ Bridge deployed and restarted"
else
    echo "⚠️  Could not deploy (robot offline or SSH key missing); checking for a running bridge."
fi

while true; do
    status=$(curl -s -m 5 "$BRIDGE_URL/health" -H "Authorization: Bearer ${REACHY_BRIDGE_TOKEN}")
    echo "$(date +%H:%M:%S) ${status:-unreachable}"
    sleep 60
done
