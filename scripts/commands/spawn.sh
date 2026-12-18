#!/bin/bash
# Wrapper to spawn an incubator agent

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

if [ "$#" -lt 3 ]; then
    echo -e "\033[1;33mUsage:\033[0m ./dev spawn <name> <archetype> \"<interests_comma_separated>\""
    echo -e "  \033[1;36mExample:\033[0m ./dev spawn Lyra historian \"ancient rome, medieval trade, paleography\""
    exit 1
fi

PYTHONPATH="$PROJECT_ROOT" "$PROJECT_ROOT/.venv/bin/python" "$PROJECT_ROOT/scripts/spawn_incubator_agent.py" "$@"
