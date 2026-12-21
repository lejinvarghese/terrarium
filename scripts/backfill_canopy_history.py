"""Backfill Canopy run history from Claude CLI transcripts.

The scheduler and activity logs only started recently, but every scheduled task
runs `claude -p`, which keeps a transcript for about a month. A transcript whose
first message is one of configs/schedule.json's prompts is a scheduled run of that
task's agent, so it yields a run, a start time and duration (outcome unknown), and the Telegram
messages and memories saved during it.

Only counts leave the transcript: the agent, a timestamp, a duration and an event
label. No message text is read into the output. Portal chats are not scheduled
tasks, so they never match and are not touched.

Writes data/scheduler_runs_backfill.jsonl and data/agent_activity_backfill.jsonl,
separate from the live logs (the Discord /status reads the tail of those).

    python3 scripts/backfill_canopy_history.py            # dry run
    python3 scripts/backfill_canopy_history.py --write
"""

import argparse
import json
import re
import shlex
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PROJECTS = Path.home() / ".claude" / "projects"
EVENTS = {
    "send_telegram_message": "sent a Telegram message",
    "add_memory": "saved a memory",
}


def prompt_of(command: str) -> str | None:
    """The prompt handed to `claude -p` in a task's pipeline, or None."""
    if "|" not in command:
        return None
    try:
        words = shlex.split(command.split("|", 1)[1])
    except ValueError:
        return None
    prompt = [w for w in words if not w.startswith("-") and w != "claude"]
    return prompt[-1].strip()[:80] if prompt else None


def schedule_prompts() -> dict[str, tuple[str, str]]:
    """First 80 chars of each task's prompt -> (agent, task name)."""
    config = json.loads((ROOT / "configs" / "schedule.json").read_text())
    tasks = config if isinstance(config, list) else config.get("tasks", [])
    found = {}
    for task in tasks:
        agent = re.search(r"build_prompt\s+(\w+)", task["command"])
        prompt = prompt_of(task["command"])
        if agent and prompt:
            found[prompt] = (agent.group(1).lower(), task["name"])
    return found


def local(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()


def earliest(path: Path, key: str = "at") -> datetime | None:
    try:
        rows = [json.loads(line) for line in path.read_text().splitlines() if line]
    except OSError:
        return None
    stamps = [datetime.fromisoformat(r[key]).astimezone() for r in rows if r.get(key)]
    return min(stamps) if stamps else None


def user_text(row: dict) -> str:
    content = row["message"]["content"]
    return (content if isinstance(content, str) else json.dumps(content)).strip()


def tool_names(row: dict) -> list[str]:
    """Names of the tools an assistant turn called."""
    if row.get("type") != "assistant":
        return []
    blocks = row["message"].get("content") or []
    return [
        b.get("name", "") for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"
    ]


def load_rows(path: Path) -> list[dict]:
    rows = []
    for line in path.open():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("timestamp"):
            rows.append(row)
    return rows


def first_user(rows: list[dict]) -> dict | None:
    return next((r for r in rows if r.get("type") == "user"), None)


def match_task(rows: list[dict], prompts: dict) -> tuple[str, str] | None:
    """(agent, task) when this transcript is a scheduled run, else None."""
    user = first_user(rows)
    if not user or user.get("entrypoint") != "sdk-cli":
        return None
    return prompts.get(user_text(user)[:80])


def run_entry(agent: str, task: str, rows: list[dict]) -> dict:
    started, ended = local(rows[0]["timestamp"]), local(rows[-1]["timestamp"])
    return {
        "task": task,
        "agent": agent,
        "at": started.replace(tzinfo=None).isoformat(timespec="seconds"),
        "ok": None,  # a transcript cannot tell a failed run from a good one
        "seconds": int((ended - started).total_seconds()),
        "source": "transcript",
    }


def session_events(agent: str, rows: list[dict]) -> list[tuple]:
    events = [(agent, "ran a session", local(rows[0]["timestamp"]))]
    for row in rows:
        for tool in tool_names(row):
            label = next((v for k, v in EVENTS.items() if tool.endswith(k)), None)
            if label:
                events.append((agent, label, local(row["timestamp"])))
    return events


def before(stamp: datetime, cutoff: datetime | None) -> bool:
    return cutoff is None or stamp < cutoff


def transcripts():
    for folder in PROJECTS.glob("*terrarium"):
        yield from folder.glob("*.jsonl")


def scan(path: Path, prompts: dict, run_cutoff, event_cutoff) -> tuple[list[dict], list[tuple]]:
    """The run and events one transcript adds, if it is a scheduled run before the cutoffs."""
    rows = load_rows(path)
    match = match_task(rows, prompts) if rows else None
    if not match:
        return [], []
    started = local(rows[0]["timestamp"])
    runs = [run_entry(*match, rows)] if before(started, run_cutoff) else []
    events = session_events(match[0], rows) if before(started, event_cutoff) else []
    return runs, events


def collect() -> tuple[list[dict], list[tuple]]:
    prompts = schedule_prompts()
    run_cutoff = earliest(DATA / "scheduler_runs.jsonl")
    event_cutoff = earliest(DATA / "agent_activity.jsonl")
    runs, events = [], []
    for path in transcripts():
        found_runs, found_events = scan(path, prompts, run_cutoff, event_cutoff)
        runs += found_runs
        events += found_events
    runs.sort(key=lambda r: r["at"])
    events.sort(key=lambda e: e[2])
    return runs, events


def save(runs: list[dict], events: list[tuple]) -> None:
    (DATA / "scheduler_runs_backfill.jsonl").write_text("".join(json.dumps(r) + "\n" for r in runs))
    lines = (
        json.dumps({"agent": a, "what": w, "at": t.isoformat(timespec="seconds")}) + "\n"
        for a, w, t in events
    )
    (DATA / "agent_activity_backfill.jsonl").write_text("".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    write = parser.parse_args().write

    runs, events = collect()
    span = f"{runs[0]['at'][:10]} .. {runs[-1]['at'][:10]}" if runs else "-"
    print(f"runs: {len(runs)}  {span}")
    print("  by agent:", dict(Counter(r["agent"] for r in runs)))
    print(f"events: {len(events)}  by type:", dict(Counter(e[1] for e in events)))
    if write:
        save(runs, events)
        print("wrote data/scheduler_runs_backfill.jsonl and data/agent_activity_backfill.jsonl")
    else:
        print("dry run; pass --write to save")


if __name__ == "__main__":
    main()
