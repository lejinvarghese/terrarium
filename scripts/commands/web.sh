#!/bin/bash
# Switch the web app between production and dev mode, restarting only the web
# service.
# Usage: dev web <dev|prod|status>

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_ROOT"

source "$SCRIPT_DIR/../lib/common.sh"
source "$SCRIPT_DIR/../lib/services.conf"
source "$SCRIPT_DIR/../lib/service_manager.sh"

MODE_FILE="web/.web-mode"

current_mode() {
    if [ -f "$MODE_FILE" ]; then
        tr -d '[:space:]' < "$MODE_FILE"
    else
        echo "prod"
    fi
}

case "$1" in
    dev|prod)
        echo "$1" > "$MODE_FILE"
        stop_service "terrarium-web" "Web" || true
        load_env
        for service in "${SERVICES[@]}"; do
            IFS='|' read -r name session display_name command working_dir width height <<< "$service"
            if [ "$name" = "web" ]; then
                start_service "$name" "$session" "$display_name" "$command" "$working_dir" "$width" "$height"
            fi
        done
        echo "Web is starting in $1 mode. Watch it with: dev attach web"
        ;;
    status)
        echo "Web mode: $(current_mode)"
        if session_exists "terrarium-web"; then
            echo "Session: running (dev attach web)"
        else
            echo "Session: not running"
        fi
        ;;
    *)
        echo "Usage: dev web <dev|prod|status>"
        echo "  dev     - hot reload, for editing the web app"
        echo "  prod    - build and serve; steady memory use (default)"
        echo "  status  - show the current mode"
        exit 1
        ;;
esac
