"""Tests for the conversation loop, using fakes for the robot, speech-to-text and agent."""

import asyncio

from src.portals.reachy.converse import (
    FILLERS,
    NUDGE,
    NUDGE_AFTER_SILENT_ROUNDS,
    Conversation,
    is_stop_phrase,
    voice_prompt,
)


def test_stop_phrases():
    assert is_stop_phrase("Stop listening.")
    assert is_stop_phrase("ok that's all")
    assert is_stop_phrase("Goodbye!")
    assert not is_stop_phrase("what is the weather")
    assert not is_stop_phrase("")


def test_voice_prompt_carries_the_question():
    prompt = voice_prompt("what time is it")
    assert prompt.endswith("what time is it") and "spoken aloud" in prompt


def _conversation(utterances, replies=None, fail_ask=False, slow_ask=0.0, filler_after=4.0):
    heard = iter(utterances)
    spoken, asked = [], []

    async def listen():
        text = next(heard, None)
        return {
            "heard": text is not None,
            "pcm": (text or "").encode(),
            "sample_rate": 16000,
            "seconds": 1.0,
        }

    async def ask(text):
        asked.append(text)
        if slow_ask:
            await asyncio.sleep(slow_ask)
        if fail_ask:
            raise RuntimeError("agent down")
        return (replies or {}).get(text, "ok")

    async def say(text):
        spoken.append(text)

    async def think():
        return None

    async def pause(_):
        return None

    convo = Conversation(
        listen=listen,
        transcribe=lambda pcm, rate: pcm.decode(),
        ask=ask,
        say=say,
        think=think,
        pause=pause,
        greeting="Hello",
        filler_after=filler_after,
    )
    return convo, spoken, asked


def test_loop_answers_then_stops_on_goodbye():
    convo, spoken, asked = _conversation(
        [None, "hello there", None, "goodbye"], replies={"hello there": "Hi!"}
    )
    asyncio.run(convo.run())
    assert asked == ["hello there"]
    assert spoken == ["Hello", "Hi!", "Okay, I'll stop listening. Goodbye."]


def test_agent_failure_is_spoken_and_the_loop_continues():
    convo, spoken, _ = _conversation(["tell me something", "stop listening"], fail_ask=True)
    asyncio.run(convo.run())
    assert spoken[1].startswith("Sorry")
    assert spoken[-1].endswith("Goodbye.")


def test_unreachable_robot_is_retried():
    calls = {"n": 0}

    async def flaky_listen():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("down")
        return {"heard": True, "pcm": b"goodbye", "sample_rate": 16000, "seconds": 1.0}

    async def noop(*_):
        return None

    convo = Conversation(
        listen=flaky_listen,
        transcribe=lambda pcm, rate: pcm.decode(),
        ask=noop,
        say=noop,
        think=noop,
        pause=noop,
    )
    asyncio.run(convo.run())
    assert calls["n"] >= 2  # the first attempt failed and capture carried on


def test_slow_agent_gets_a_spoken_filler_before_the_answer():
    convo, spoken, _ = _conversation(
        ["what is new", "goodbye"],
        replies={"what is new": "Plenty."},
        slow_ask=0.1,
        filler_after=0.01,
    )
    asyncio.run(convo.run())
    assert spoken[0] == "Hello"
    assert spoken[1] in FILLERS and spoken[2] == "Plenty."


def test_quiet_room_gets_one_nudge():
    convo, spoken, _ = _conversation([None] * NUDGE_AFTER_SILENT_ROUNDS + ["goodbye"])
    asyncio.run(convo.run())
    assert spoken.count(NUDGE) == 1


def test_strip_wake_word():
    from src.portals.reachy.converse import strip_wake_word

    assert strip_wake_word("Hey Casper, what's the weather?", "casper") == "what's the weather"
    assert strip_wake_word("Kasia what time is it", "cassia") == "what time is it"
    assert strip_wake_word("Casper", "casper") == ""
    assert strip_wake_word("what did the cat do", "casper") is None
    assert strip_wake_word("so I told him that casper was late today", "casper") is None


def _wake_conversation(heard, replies, spoken, clock):
    queue = list(heard)

    async def listen():
        if clock[0] == 0.0 and queue and queue[0] == "unaddressed later":
            clock[0] += 60  # the follow-up window lapsed before this was spoken
        return {"heard": True, "pcm": b"", "sample_rate": 16000, "seconds": 1.0}

    async def ask(text):
        replies.append(text)
        return "ok"

    async def say(text):
        spoken.append(text)

    async def think():
        return None

    async def pause(_):
        return None

    from src.portals.reachy.converse import Conversation

    return Conversation(
        listen=listen,
        transcribe=lambda pcm, rate: queue.pop(0),
        ask=ask,
        say=say,
        think=think,
        pause=pause,
        wake_word="casper",
        follow_up=10,
        clock=lambda: clock[0],
    )


def test_wake_word_gates_then_allows_follow_ups():
    import asyncio

    heard = ["idle chatter", "Casper, hello", "and another thing", "stop listening"]
    replies, spoken, clock = [], [], [0.0]
    conversation = _wake_conversation(heard, replies, spoken, clock)
    asyncio.run(conversation.run())
    assert replies == ["hello", "and another thing"]
    assert spoken[-1] == "Okay, I'll stop listening. Goodbye."


def test_wake_window_expires():
    heard = ["Casper hello", "unaddressed later", "casper stop listening"]
    replies, spoken, clock = [], [], [0.0]
    conversation = _wake_conversation(heard, replies, spoken, clock)
    times = iter([0.0, 60.0, 61.0])
    script = iter(heard)

    async def listen():
        text = next(script, None)
        if text is None:
            await asyncio.sleep(0.01)
            return {"heard": False, "seconds": 0}
        while len(spoken) < min(heard.index(text), 1):  # only after the first reply
            await asyncio.sleep(0)
        clock[0] = next(times)
        return {"heard": True, "pcm": b"", "sample_rate": 16000, "seconds": 1.0}

    conversation.listen = listen
    asyncio.run(conversation.run())
    assert replies == ["hello"]


def test_slow_transcription_does_not_close_the_window():
    import asyncio

    heard = ["Casper", "tell me more", "stop listening"]
    replies, spoken, clock = [], [], [0.0]
    conversation = _wake_conversation(heard, replies, spoken, clock)
    base = conversation.transcribe

    def slow(pcm, rate):
        clock[0] += 30  # transcribing took longer than the follow-up window
        return base(pcm, rate)

    conversation.transcribe = slow
    conversation.follow_up = 20
    asyncio.run(conversation.run())
    assert replies == ["tell me more"]


def test_listening_continues_while_the_agent_thinks():
    """An utterance spoken during a slow answer is captured, not lost."""
    heard = iter(["what is new", "and one more thing", "goodbye"])
    captured_during_answer = []
    state = {"answering": False}

    async def listen():
        await asyncio.sleep(0.02)
        text = next(heard, None)
        if state["answering"] and text:
            captured_during_answer.append(text)
        return {
            "heard": text is not None,
            "pcm": (text or "").encode(),
            "sample_rate": 16000,
            "seconds": 1.0,
        }

    async def ask(text):
        state["answering"] = True
        await asyncio.sleep(0.3)
        state["answering"] = False
        return "ok"

    async def noop(*_):
        return None

    convo = Conversation(
        listen=listen,
        transcribe=lambda pcm, rate: pcm.decode(),
        ask=ask,
        say=noop,
        think=noop,
        pause=noop,
        greeting=None,
        filler_after=10,
    )
    asyncio.run(convo.run())
    assert captured_during_answer  # the microphone stayed open
