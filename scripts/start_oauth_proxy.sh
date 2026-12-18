#!/bin/bash
# Start OAuth callback proxy using unified auth proxy
# Forwards port 3502 → 3501 for OAuth callbacks (no auth required)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT/src/authentication"

# Install dependencies if needed
if [ ! -d "node_modules" ]; then
    echo "Installing auth proxy dependencies..."
    npm install
fi

# Start OAuth proxy (no authentication required)
SERVICE=oauth node server.js
