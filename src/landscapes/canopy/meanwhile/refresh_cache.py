#!/usr/bin/env python3
"""Fetch Meanwhile's headlines once, without its screen, and save them to its cache.

Meanwhile only gathers headlines while its terminal view is open. This runs the same
fetcher a single time and exits, so a scheduler can keep the cache current for the
Canopy's Meanwhile cell. meanwhile.py itself is not modified.
"""

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_meanwhile():
    spec = importlib.util.spec_from_file_location("meanwhile", HERE / "meanwhile.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    meanwhile = load_meanwhile()
    cfg = meanwhile.load_config()
    feed = meanwhile.Newsfeed(cfg, meanwhile.resolve_api_key(cfg))
    feed.fetch()
    print(f"meanwhile: {len(feed.items)} headlines, {feed.status}")
    return 0 if feed.items and feed.fetched_at else 1


if __name__ == "__main__":
    sys.exit(main())
