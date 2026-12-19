#!/usr/bin/env python3
"""Run simulated cafe evenings on the real model and score them.

Each seed gets a throwaway database seeded with the real journals (read-only), so
prompt changes can be compared on repetition, direct address, "I found..."
announcements, side tables and skipped turns without touching live data.

  PYTHONPATH=. .venv/bin/python scripts/cafe_sim.py LABEL TURNS SEED[,SEED...] [-v]
"""

import logging

logging.basicConfig(level=logging.WARNING, format="%(message)s")
for noisy in ("httpx", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
import json
import random
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.landscapes.undergrowth.incubator.cafe import Cafe
from src.landscapes.undergrowth.incubator.cafe_store import CafeStore

OPEN = re.compile(
    r"^(i found|i've found|today i|i noticed|i observed|i discovered|i stumbled|i came across|that's|that is|i agree|absolutely|great|i'm curious|i'm intrigued|i like how|it's fascinating)",
    re.I,
)


def _seed_journals(st):
    src = sqlite3.connect(f"file:{ROOT}/data/incubator_lean.db?mode=ro", uri=True)
    for row in src.execute(
        "select agent_id, day, summary, ts from journal order by day desc limit 40"
    ):
        st.conn.execute("insert or ignore into journal values (?,?,?,?)", row)
    st.conn.commit()
    src.close()


def _bigrams(texts):
    words = (re.findall(r"\w+", x.lower()) for x in texts)
    return [tuple(w[i : i + 2]) for w in words for i in range(len(w) - 1)]


def _is_addressed(p, names):
    mentioned = any(n in p["content"].lower() for n in names if n != p["agent_name"].lower())
    return bool(p["to_agent"]) or mentioned


def _metrics(st, c, r, seed, elapsed):
    every = st.posts(r["session_id"])
    posts = [p for p in every if p["kind"] == "say"]
    names = [n.lower() for n in c.by_name]
    texts = [p["content"] for p in posts]
    grams = _bigrams(texts)
    n = max(1, len(posts))
    return {
        "seed": seed,
        "turns": r["turns"],
        "skipped": r["skipped"],
        "sec": round(elapsed),
        "distinct2": round(len(set(grams)) / max(1, len(grams)), 2),
        "addressed%": round(100 * sum(_is_addressed(p, names) for p in posts) / n),
        "announce%": round(100 * sum(1 for x in texts if OPEN.match(x.strip())) / n),
        "words": round(sum(len(x.split()) for x in texts) / n, 1),
        "tables": st.conn.execute("select count(*) from cafe_tables").fetchone()[0],
        "leaves": sum(1 for p in every if p["content"].endswith("heads home.")),
    }


def run(seed, turns, label):
    d = tempfile.mkdtemp(prefix="cafe_sim_")
    st = CafeStore(f"{d}/s.db", f"{d}/logs")
    _seed_journals(st)
    c = Cafe(st, rng=random.Random(seed), max_turns=turns)
    t = time.time()
    r = c.run("2026-02-01")
    m = _metrics(st, c, r, seed, time.time() - t)
    if "-v" in sys.argv:
        for p in st.posts(r["session_id"]):
            w = "" if p["table_id"] is None else f" [t{p['table_id']}]"
            print(f"  {p['agent_name']}{w}: {p['content']}")
    print(label, json.dumps(m), flush=True)
    st.close()
    return m


if __name__ == "__main__":
    label = sys.argv[1]
    turns = int(sys.argv[2])
    ms = [run(s, turns, label) for s in [int(x) for x in sys.argv[3].split(",")]]

    def avg(k):
        return round(sum(m[k] for m in ms) / len(ms), 2)

    print(
        "AVG",
        label,
        {
            k: avg(k)
            for k in ["distinct2", "addressed%", "announce%", "words", "tables", "skipped", "sec"]
        },
    )
