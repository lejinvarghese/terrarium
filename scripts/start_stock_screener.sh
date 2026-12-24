#!/bin/bash
# Start Stock Screener application
#
# Looks in $STOCK_SCREENER_PATH, else the stock-screener checkout next to this repo
# (git clone https://github.com/lejinvarghese/stock-screener.git).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STOCK_SCREENER_DIR="${STOCK_SCREENER_PATH:-$SCRIPT_DIR/../../stock-screener}"

if [ ! -f "$STOCK_SCREENER_DIR/app.py" ]; then
    echo "❌ Stock screener not found at $STOCK_SCREENER_DIR"
    echo "   Clone it there, or set STOCK_SCREENER_PATH in .env"
    exit 1
fi
cd "$STOCK_SCREENER_DIR" || exit 1

# Activate virtual environment
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "❌ No virtual environment in $STOCK_SCREENER_DIR (run: uv venv --python 3.11 && uv pip install -r requirements.txt)"
    exit 1
fi

# Start the application
python app.py --port 5004
