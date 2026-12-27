"""The Discord relay of the cafe thread."""

import asyncio

from src.landscapes.undergrowth.cafe_store import CafeStore
from src.portals.core import synths
from src.portals.discord import quarks


class Voices:
    def __init__(self, fail_on=None):
        self.sent, self.fail_on = [], fail_on

    async def speak(self, persona, text, channel):
        if text == self.fail_on:
            raise RuntimeError("discord is down")
        self.sent.append((persona, text))


def _store(tmp_path):
    return lambda: CafeStore(str(tmp_path / "s.db"), str(tmp_path / "logs"))


def _mirror(tmp_path, voices):
    m = quarks.Mirror(voices, store_factory=_store(tmp_path))
    m.channels = [object()]
    return m


def _evening(tmp_path):
    st = _store(tmp_path)()
    sid = st.open_session("undergrowth", "2026-02-01", ["A001"], [])
    st.add_post(sid, None, "Quark", "Quarks is open.", "system")
    st.add_post(sid, "A001", "Atlas", "Aria, what did you hear?", "say", None, "Aria")
    st.add_post(sid, "A002", "Aria", "A new record.", "say", 1)
    st.close()
    return sid


def test_lines_are_spoken_in_order_under_each_name(tmp_path):
    _evening(tmp_path)
    voices = Voices()
    assert asyncio.run(_mirror(tmp_path, voices).pump()) == 3
    assert [p for p, _ in voices.sent] == ["quark", "atlas", "aria"]
    assert voices.sent[0][1] == "*Quarks is open.*"
    assert voices.sent[2][1].endswith("-# ↳ side table")


def test_nothing_is_repeated_after_a_restart(tmp_path):
    _evening(tmp_path)
    first = Voices()
    asyncio.run(_mirror(tmp_path, first).pump())
    second = Voices()
    assert asyncio.run(_mirror(tmp_path, second).pump()) == 0
    assert second.sent == []


def test_a_failed_post_is_retried_not_skipped(tmp_path):
    _evening(tmp_path)
    broken = Voices(fail_on="Aria, what did you hear?")
    assert asyncio.run(_mirror(tmp_path, broken).pump()) == 1
    healed = Voices()
    asyncio.run(_mirror(tmp_path, healed).pump())
    assert [t for _, t in healed.sent][0] == "Aria, what did you hear?"
    assert len(healed.sent) == 2


def test_finished_evenings_are_not_replayed_when_the_mirror_starts(tmp_path):
    sid = _evening(tmp_path)
    st = _store(tmp_path)()
    st.close_session(sid, "done")
    m = _mirror(tmp_path, Voices())
    m._baseline()
    assert asyncio.run(m.pump()) == 0


def test_synths_come_from_the_registry():
    names = synths.roster()
    assert names["lyra"] == "A007" and len(names) == len(synths.profiles())


class _Voices:
    def __init__(self):
        self.said = []

    async def speak(self, persona, content, channel):
        self.said.append((persona, content, channel))


def test_finds_are_spoken_in_the_synths_own_name_and_marked_posted(tmp_path):
    import asyncio

    from src.landscapes.undergrowth.store import Store
    from src.portals.discord.finds import FindsRelay

    path = tmp_path / "f.db"
    seed = Store(path, tmp_path / "logs")
    seed.add_find("A002", "Aria", "a dark ambient label")
    seed.close()

    voices = _Voices()
    relay = FindsRelay(voices, lambda: Store(path, tmp_path / "logs"))
    relay.channels = ["#finds"]
    assert asyncio.run(relay.pump()) == 1
    assert voices.said == [("aria", "a dark ambient label", "#finds")]
    assert asyncio.run(relay.pump()) == 0  # nothing posted twice
