"""The Canopy: the Claude agents who tend the user's days.

The Canopy is the sunlit layer above the Undergrowth. Its residents are the agents
defined in `.claude/agents`: they plan, research, create, cook and train, and they
reach the user through the portals (Telegram, Discord, Reachy) and the scheduler.
They carry the user's private memory, so they live in their own landscape.

The Canopy may know about the Undergrowth - it can list and talk to its synths. The
Undergrowth knows nothing of the Canopy (see `src.landscapes.knows`).
"""

from pathlib import Path

LANDSCAPE_ID = "canopy"
AGENTS_DIR = Path(__file__).resolve().parents[3] / ".claude" / "agents"
TEMPLATES = {"bot.example"}


def agents() -> list[str]:
    """Names of every agent in the Canopy, from their persona files."""
    if not AGENTS_DIR.exists():
        return []
    return sorted(f.stem for f in AGENTS_DIR.glob("*.md") if f.stem not in TEMPLATES)
