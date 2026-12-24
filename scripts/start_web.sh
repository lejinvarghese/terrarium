#!/bin/bash
# Start the Terrarium web app.
#
# prod (default): builds when the sources changed, then runs `next start`.
#                 Small, steady memory use; no hot reload.
# dev:            runs `next dev` with hot reload, for editing the web app.
#
# The mode is WEB_MODE (dev|prod) from the environment, else the contents of
# web/.web-mode, else prod. `./dev web dev|prod` writes that file and restarts
# only the web service.

set -e
cd "$(dirname "${BASH_SOURCE[0]}")/../web"

MODE="${WEB_MODE:-}"
if [ -z "$MODE" ] && [ -f .web-mode ]; then
    MODE="$(tr -d '[:space:]' < .web-mode)"
fi
MODE="${MODE:-prod}"

case "$MODE" in
    dev|prod) ;;
    *) echo "Unknown web mode '$MODE' (use dev or prod)"; exit 1 ;;
esac

# A dev .next and a production build are not interchangeable: start clean when
# the mode changes.
MARKER=".next/.terrarium-mode"
if [ -d .next ] && [ "$(cat "$MARKER" 2>/dev/null)" != "$MODE" ]; then
    rm -rf .next
fi

if [ "$MODE" = "dev" ]; then
    mkdir -p .next
    echo dev > "$MARKER"
    echo "Web: dev mode (hot reload, heap capped at 1536 MB)"
    NODE_OPTIONS=--max-old-space-size=1536 exec npm run dev
fi

needs_build() {
    [ -f .next/BUILD_ID ] || return 0
    [ -n "$(find app components config data hooks lib public styles utils \
        middleware.ts next.config.js package.json tsconfig.json .env.local \
        -newer .next/BUILD_ID -print -quit 2>/dev/null)" ]
}

if needs_build; then
    echo "Web: building for production."
    NODE_OPTIONS=--max-old-space-size=2560 npm run build
    echo prod > "$MARKER"
fi

echo "Web: production mode (heap capped at 1024 MB)"
NODE_OPTIONS=--max-old-space-size=1024 exec npm run start
