"""Read-only access to mise's flavour graph data (raw JSON), for the MCP server.

Kept free of heavy imports so it can be tested on its own. Every failure mode
(mise not checked out, file missing, bad JSON) comes back as an apology dict
rather than an exception, so the MCP server is never affected by mise's state.

Location: MISE_PATH (the mise checkout), else a ``mise`` folder next to this repo.
"""

import json
import os
from pathlib import Path

DATASETS = {
    # name -> (path under mise, where the list of records lives in the file)
    "ingredients": ("data/derived/mise_936_ingredients.json", None),
    "key_odorants": ("public/key_odorants.json", "ingredients"),
}

MAX_MATCHES = 5
APOLOGY = "Sorry, I couldn't read the mise flavour graph"


def _mise_root() -> Path:
    env = os.getenv("MISE_PATH")
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parents[3] / "mise"


def _load(dataset: str) -> list | dict:
    rel, key = DATASETS[dataset]
    with open(_mise_root() / rel, encoding="utf-8") as f:
        data = json.load(f)
    return data[key] if key else data


def _name(rec, fallback: str = "") -> str:
    return str(rec.get("name", fallback)) if isinstance(rec, dict) else fallback


def _load_pairs(dataset: str) -> list[tuple[str, object]]:
    """(name, record) pairs; key_odorants is {name: record}, ingredients a list of records."""
    data = _load(dataset)
    if isinstance(data, dict):
        return list(data.items())
    return [(_name(r), r) for r in data]


def _lookup(dataset: str, pairs: list, ingredient: str) -> dict:
    q = ingredient.strip().lower()
    found = [(n, r) for n, r in pairs if n.lower() == q] or [
        (n, r) for n, r in pairs if q in n.lower()
    ]
    if not found:
        return {
            "dataset": dataset,
            "matches": [],
            "message": f"Sorry, nothing in the mise {dataset} data matches '{ingredient}'.",
        }
    return {
        "dataset": dataset,
        "matches": [r for _, r in found[:MAX_MATCHES]],
        "truncated": len(found) > MAX_MATCHES,
    }


def _read(dataset: str, ingredient: str | None) -> dict:
    if dataset not in DATASETS:
        return {
            "error": f"Sorry, I don't know the dataset '{dataset}'.",
            "datasets": sorted(DATASETS),
        }
    try:
        pairs = _load_pairs(dataset)
    except FileNotFoundError:
        return {
            "error": f"{APOLOGY}: its data wasn't found. Is mise checked out next to terrarium (or MISE_PATH set)?"
        }
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {"error": f"{APOLOGY}: the data couldn't be read ({type(e).__name__})."}
    if not ingredient:
        return {"dataset": dataset, "count": len(pairs), "names": sorted(n for n, _ in pairs if n)}
    return _lookup(dataset, pairs, ingredient)


def read_flavor_graph(dataset: str = "ingredients", ingredient: str | None = None) -> dict:
    """Return raw flavour-graph records from mise, or an apology if they can't be read."""
    try:
        return _read(dataset, ingredient)
    except Exception as e:  # never let this tool take the server down
        return {"error": f"{APOLOGY} ({type(e).__name__})."}
