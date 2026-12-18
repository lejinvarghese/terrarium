#!/bin/bash
# Send speech and gestures to Reachy: dev reachy say "hello" | emote happy | status

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_ROOT" || exit 1

PYTHONPATH="$PROJECT_ROOT" exec uv run --no-project --python 3.11 --quiet \
    --with httpx --with python-dotenv --with click --with numpy --with faster-whisper \
    python -m src.portals.reachy.cli "$@"
