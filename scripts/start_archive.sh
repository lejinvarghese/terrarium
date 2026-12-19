#!/bin/bash
# Start Open Notebook Docker container with proper configuration

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

# Load environment variables
if [ -f .env ]; then
    export $(grep -v '^#' .env | xargs)
fi

# The browser calls API_URL for /api. Pointing it at the Archive address itself keeps
# the calls same-origin, so they pass the auth proxy and need no CORS. Unset, the app
# defaults to http://localhost:5055, which a remote browser cannot reach.
if [ -n "$TUNNEL_DOMAIN" ]; then
    API_URL="https://archive.${TUNNEL_DOMAIN}"
else
    API_URL="http://localhost:5055"
fi

echo "Starting Open Notebook with API URL: $API_URL"

docker run --rm --name open-notebook \
    -p 8502:8502 \
    -p 5055:5055 \
    -v ./data/archive_data:/app/data \
    -v ./data/mydata_surrealdb:/mydata \
    -e OPENAI_API_KEY="$OPENAI_API_KEY" \
    -e ANTHROPIC_API_KEY="$ANTHROPIC_API_KEY" \
    -e TAVILY_API_KEY="$TAVILY_API_KEY" \
    -e SURREAL_USER=root \
    -e SURREAL_PASS=root \
    -e SURREAL_NAMESPACE=terrarium \
    -e SURREAL_DATABASE=notebook \
    -e API_URL="$API_URL" \
    lfnovo/open_notebook:v1-latest-single
