"""What the terrarium has been doing.

Three sources, one digest: sessions in the current channel (SQLite), what the
scheduler is set to run (configs/schedule.json plus whether the engine process
is alive), and what each agent last actually did - Claude agents from their
episodic memories in Qdrant, incubator agents from their episode log.
"""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from src.core import activity
from src.engine import memory_store
from src.engine.scheduler import RUN_LOG
from src.landscapes.undergrowth.incubator.cafe_store import CafeStore
from src.landscapes.undergrowth.incubator.config import LANDSCAPE_NAME
from src.landscapes.undergrowth.incubator.store import Store
from src.portals.core.personas import display_name
from src.portals.discord import synths

SCHEDULE_PATH = Path(__file__).parent.parent.parent.parent / "configs" / "schedule.json"
NEVER = datetime.fromtimestamp(0, UTC)  # sorts after everything real
SCHEDULER_PROCESS = "engine.scheduler|engine/scheduler"


def ago(timestamp: str | None) -> str:
    """Render an ISO timestamp as a rough age."""
    if not timestamp:
        return "unknown"
    try:
        then = datetime.fromisoformat(timestamp)
    except ValueError:
        return "unknown"

    minutes = int((datetime.now(then.tzinfo) - then).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 0)}m ago"
    if minutes < 1440:
        return f"{minutes // 60}h ago"
    return f"{minutes // 1440}d ago"


def _trim(text: str, width: int = 90) -> str:
    """One-line preview of a memory or summary."""
    flat = " ".join((text or "").split())
    return flat[: width - 1] + "…" if len(flat) > width else flat


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def channel_sessions(sessions, channel_id: int) -> str:
    """Which agents are mid-conversation in this channel."""
    rows = sessions.list_user_sessions(channel_id)
    if not rows:
        return "Nobody has spoken here yet."
    return "\n".join(
        f"{display_name(r['persona'])} · {r['message_count']} "
        f"message{'' if r['message_count'] == 1 else 's'} · {ago(r['updated_at'])}"
        for r in rows
    )


def last_runs(limit: int = 3000) -> dict[str, dict]:
    """The latest logged run of each task, by task name."""
    try:
        lines = RUN_LOG.read_text().splitlines()[-limit:]
    except OSError:
        return {}
    latest: dict[str, dict] = {}
    for line in lines:  # oldest first, so later runs overwrite earlier ones
        try:
            run = json.loads(line)
            latest[run["task"]] = run
        except (ValueError, KeyError):
            continue
    return latest


def _latest_run_per_agent() -> dict[str, dict]:
    newest: dict[str, dict] = {}
    for run in last_runs().values():
        agent = run.get("agent")
        if agent and (agent not in newest or run["at"] > newest[agent]["at"]):
            newest[agent] = run
    return newest


def _ran(run: dict | None) -> str:
    if not run:
        return ""
    return f" · {'✅' if run['ok'] else '❌'} {ago(run['at'])}"


def scheduler_status() -> str:
    """Whether the engine is alive, and what it runs today."""
    alive = subprocess.run(
        ["pgrep", "-f", SCHEDULER_PROCESS], capture_output=True, text=True
    ).returncode
    header = "🟢 engine running" if alive == 0 else "🔴 engine stopped"

    try:
        tasks = json.loads(SCHEDULE_PATH.read_text())["tasks"]
    except (OSError, ValueError, KeyError):
        return f"{header}\nNo schedule config found."

    today = datetime.now().strftime("%A").lower()
    due = [t for t in tasks if "day" in t["schedule"] or today in t["schedule"]]
    runs = last_runs()
    lines = [
        f"• {t['name']} — {t['schedule'].removeprefix('every ')}{_ran(runs.get(t['name']))}"
        for t in due[:8]
    ]
    return f"{header} · {len(tasks)} tasks registered\n**Today:**\n" + (
        "\n".join(lines) or "Nothing scheduled today."
    )


def _when(timestamp: str) -> datetime:
    """A timestamp as an aware datetime; one with no zone is local time."""
    return datetime.fromisoformat(timestamp).astimezone()


def _traces(agent: str, memories: dict, runs: dict, seen: dict) -> list[tuple[datetime, str]]:
    """Every trace we have of this agent, as (when, what)."""
    found = []
    if agent in memories:
        found.append((_when(memories[agent]["created_at"]), _trim(memories[agent]["memory"], 70)))
    if agent in seen:
        found.append((_when(seen[agent]["at"]), seen[agent]["what"]))
    if agent in runs:
        run = runs[agent]
        found.append((_when(run["at"]), f"{'ran' if run['ok'] else 'failed'}: {run['task']}"))
    return found


def agent_activity(agents: list[str]) -> str:
    """The latest trace of each Claude agent, from whichever source saw it last.

    Memories, the activity ledger and the scheduler's run log each know part of
    the story - a task that only queues music never saves a memory - so the
    freshest of them wins. Only the agents given count: the memory store also
    holds ids that are not agents (tests, the system), which would otherwise
    show up as stale activity.
    """
    memories: dict[str, dict] = {}
    for memory in memory_store.get_all(category="episodic", limit=5000):  # newest first
        if memory.get("agent_id") in agents:
            memories.setdefault(memory["agent_id"], memory)
    runs = _latest_run_per_agent()
    seen = activity.last_seen()

    rows = []
    for agent in agents:
        traces = _traces(agent, memories, runs, seen)
        when, what = max(traces, default=(None, "no activity on record"))
        rows.append((when, agent, what))

    rows.sort(key=lambda r: r[0] or NEVER, reverse=True)
    return "\n".join(
        f"{display_name(agent)} · {ago(when.isoformat()) if when else 'never'}\n-# {what}"
        for when, agent, what in rows
    )


def incubator_activity() -> str:
    """Each synth's most recent completed exploration, quiet ones included."""
    store = Store()
    try:
        lines = [_synth_line(store, card) for card in synths.profiles()]
    finally:
        store.close()
    return "\n".join(lines)


def _synth_line(store: Store, card: dict) -> str:
    episodes = [e for e in store.recent_episodes(card["id"], limit=10) if e["summary"]]
    if not episodes:
        return f"{display_name(card['name'])} · no explorations yet"
    e = episodes[0]
    return (
        f"{display_name(card['name'])} · {ago(e['ended_at'] or e['started_at'])} · "
        f"{e['num_tool_calls'] or 0} tool calls\n-# {_trim(e['summary'], 70)}"
    )


def cafe_activity() -> str:
    """The latest evening: who came, how it went, and whether it is still going."""
    store = CafeStore()
    try:
        row = store.conn.execute(
            "SELECT * FROM cafe_sessions WHERE landscape=? ORDER BY day DESC LIMIT 1",
            (LANDSCAPE_NAME,),
        ).fetchone()
        if not row:
            return "No evening yet."
        session = dict(row)
        said = store.conn.execute(
            "SELECT COUNT(*) FROM cafe_posts WHERE session_id=? AND kind='say'", (session["id"],)
        ).fetchone()[0]
    finally:
        store.close()

    here = len(json.loads(session["attendees"]))
    state = "🟢 open now" if session["status"] == "running" else ago(session["ended_at"])
    return (
        f"{session['day']} · {here} synths · {said} lines · {state}\n"
        f"-# {_trim(session['summary'] or 'Still going.', 140)}"
    )
