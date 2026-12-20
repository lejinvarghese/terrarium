"""One-way awareness in the Discord portal: the Canopy sees the Undergrowth, not the reverse."""

import pytest

from src.landscapes import canopy
from src.portals.discord import bot


def test_a_synth_is_told_only_about_other_synths():
    brief = bot.roster_brief("undergrowth").lower()
    assert "@atlas" in brief and "@lyra" in brief
    assert not any(f"@{name}" in brief for name in canopy.agents())
    assert "canopy" not in brief


def test_a_canopy_agent_is_told_about_both_landscapes():
    brief = bot.roster_brief("canopy").lower()
    assert "@atlas" in brief and f"@{canopy.agents()[0]}" in brief


@pytest.mark.parametrize(
    "speaker, target, allowed",
    [
        (None, "atlas", True),  # people can call anyone
        (None, "nyx", True),
        ("nyx", "atlas", True),  # the Canopy may call on the Undergrowth
        ("atlas", "aria", True),  # synths may call each other
        ("atlas", "nyx", False),  # but a synth cannot summon the Canopy
        ("system", "nyx", True),  # the host and other unknown voices are not agents
    ],
)
def test_who_may_call_whom(speaker, target, allowed):
    assert bot.may_address(speaker, target) is allowed
