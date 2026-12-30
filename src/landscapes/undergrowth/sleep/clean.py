"""Deterministic clean-up of what a synth did in a day.

Only fixes with one right answer happen here: tool calls written out as prose
become calls, recipients become plain names, and failures, repeats and runaways go.
"""

import ast
import json
import re

from src.landscapes.undergrowth.tools import SHARE_SCHEMAS, TOOL_SCHEMAS, Toolbox, by_name

SCHEMAS = {s["function"]["name"]: s["function"]["parameters"] for s in TOOL_SCHEMAS}
SCHEMAS["share_to_discord"] = SHARE_SCHEMAS["discord"]["function"]["parameters"]
RENAMED = {"send_telegram_message": "share_to_discord"}  # same text, no recipient

FAILED = re.compile(
    r"error:|failed|Unknown tool|not available|no results|is not text|already (?:shared|ran|read|left|saved)|shared enough|There is no place"
)
CALL_START = re.compile(r"\b(" + "|".join([*SCHEMAS, *RENAMED]) + r")\s*\(")
TOOL_TALK = re.compile(
    r"</?tool_call>|<function=|\"arguments\"|\b\w+_(?:search|fetch|message|self|discord)\b"
)
PROMISE = re.compile(
    r"\b(?:I will|I'll|I'm going to|let me|let's|I should|next, I|would you like)\b"
    r".{0,80}?\b(?:search|fetch|share|send|messag|read|explor|look|proceed|investigat|continu|dive|delve|navigat|focus)",
    re.I,
)
# A remark about a call that failed, once that call is gone, would teach made-up failures.
FAILURE_TALK = re.compile(
    r"\b(?:40[0-9]|50[0-9])\b.{0,30}\b(?:error|forbidden|not found)|\bPDF\b|failed to|unable to"
    r"|(?:not|n't|cannot) (?:be )?(?:accessib|readabl|found|access|read|fetch)|issue (?:with )?fetch",
    re.I,
)
ADDRESSING = re.compile(r"\bA00\d\b|\(cafe\)|\(main\)", re.I)  # board talk, not content
BRACKET = re.compile(r'"(?:\\.|[^"\\])*"|[()]', re.S)
CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
HEADING = re.compile(
    r"^\s*(?:#+\s*)?\**\s*(?:my\s+)?journal entry\b.*?[:*]*\**\s*(?:\n|$|(?<=:))", re.I
)
MAX_SAY = 1200
MIN_SAY = 40  # of a message or a post
MIN_REMARK = 80
JOURNAL_SENTENCES = 5
SAME_NOTE = 0.45  # of their words in common: one find, told again


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def clean_args(agent_id: str, name: str, args: dict) -> tuple[str, dict] | None:
    """The call in its proper form, or None when there is no single right answer."""
    name = RENAMED.get(name, name)
    schema = SCHEMAS.get(name)
    if schema is None:
        return None
    args = {k: v.strip() for k, v in args.items() if k in schema["properties"] and _text(v)}
    complete = set(schema.get("required", [])) <= set(args)
    if not complete or not _presentable(name, args):
        return None
    if "to" in args:
        found = Toolbox._synth_ids(args["to"], agent_id)
        if len(found) != 1 or found == [agent_id]:
            return None
        args["to"] = by_name(found[0])
    return name, args


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _presentable(name: str, args: dict) -> bool:
    """Tidies the text of a call in place; False when what it says is not worth learning."""
    if name == "web_fetch":
        return not re.search(r"\.pdf\b", args["url"], re.I)  # the tool cannot read these
    if name == "web_search":
        return not TOOL_TALK.search(args["query"])
    field = {"write_message": "content", "share_to_discord": "text"}.get(name)
    if field:
        args[field] = " ".join(_plain_sentences(args[field]))
        return len(args[field]) >= MIN_SAY
    return True


def _plain_sentences(text: str, unwanted=(PROMISE, TOOL_TALK, ADDRESSING)) -> list[str]:
    return [s for s in _sentences(text) if not any(p.search(s) for p in unwanted)]


def _balanced(text: str, start: int) -> str | None:
    """The source of the call opening at `start`, up to its closing bracket."""
    depth = 0
    for m in BRACKET.finditer(text, start):
        depth += {"(": 1, ")": -1}.get(m.group(), 0)  # a whole quoted string counts for nothing
        if depth == 0:
            return text[start : m.end()]
    return None


def _parse(name: str, bracketed: str) -> dict | None:
    try:
        call = ast.parse(f"f{bracketed}", mode="eval").body
        order = list(SCHEMAS.get(name, {"properties": {"text": 0}})["properties"])
        args = {k: ast.literal_eval(v) for k, v in zip(order, call.args, strict=False)}
        args.update({k.arg: ast.literal_eval(k.value) for k in call.keywords if k.arg})
        return args
    except (SyntaxError, ValueError, AttributeError):
        return None


def prose_calls(agent_id: str, text: str) -> list[tuple[str, dict]]:
    """Tool calls a synth typed into its prose instead of making."""
    found = []
    for m in CALL_START.finditer(text):
        source = _balanced(text, m.end() - 1)
        args = _parse(m.group(1), source) if source else None
        fixed = clean_args(agent_id, m.group(1), args) if args else None
        if fixed and fixed not in found:
            found.append(fixed)
    return found


def clean_lead(text: str) -> str:
    """What a synth said in the same breath as a call. Its promise to act is kept: it acted."""
    if CJK.search(text) or len(text) > 6000 or FAILURE_TALK.search(text):
        return ""
    text = re.sub(r"```.*?(?:```|\Z)", "", text, flags=re.S)
    lines = (" ".join(_plain_sentences(p, (TOOL_TALK, ADDRESSING))) for p in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return text if len(text) <= MAX_SAY else ""


def clean_say(text: str) -> str | None:
    """A synth's remark without tool talk or promises to act; None if little is left."""
    if CJK.search(text) or len(text) > 6000 or FAILURE_TALK.search(text):
        return None
    text = re.sub(r"```.*?(?:```|\Z)", "", text, flags=re.S)
    paragraphs = []
    for para in text.split("\n"):
        paragraphs.append(" ".join(_plain_sentences(para)))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()
    text = re.sub(r"(?:\n|^)[^\n]{0,300}:\s*$", "", text).strip()  # an intro to nothing
    return text if MIN_REMARK <= len(text) <= MAX_SAY else None


def clean_journal(text: str) -> str | None:
    """The entry itself: no title, no message pasted underneath, a handful of sentences."""
    if CJK.search(text):
        return None
    text = HEADING.sub("", text[:4000].strip(), count=1)
    text = re.split(r"\n\s*(?:#+ |\*\*[^*\n]+\*\*:?\s*\n|---)", text.strip())[0]
    if TOOL_TALK.search(text) or re.match(r"(?:Dear|Subject|Hi|Hello)\b", text):
        return None
    kept = _plain_sentences(" ".join(text.split()), unwanted=(ADDRESSING,))
    text = " ".join(kept[:JOURNAL_SENTENCES])
    return text if 80 <= len(text) <= 1500 else None


def _seen_url(url: str, seen: str) -> bool:
    return url.startswith("http") and url in seen


class _Day:
    """An episode's turns as they are kept, each once."""

    def __init__(self, agent_id: str):
        self.agent_id = agent_id
        self.turns: list[dict] = []
        self.done: set = set()
        self.seen = ""  # everything the tools have shown so far
        self.notes: list[set[str]] = []
        self.lead = ""  # words waiting for the call made in the same turn

    def _once(self, key, turn: dict) -> bool:
        if key in self.done:
            return False
        self.done.add(key)
        self.turns.append(turn)
        return True

    def called(self, call: tuple[str, dict], result: str, fixed: bool, lead: str = "") -> bool:
        name, args = call
        if name == "write_message" and self._said_before(args["content"]):
            return False
        about = {k: v for k, v in args.items() if k != "to"}  # a note counts by what it says
        key = (name, json.dumps(about, sort_keys=True).lower())
        turn = {"call": name, "args": args, "result": result, "fixed": fixed, "lead": lead}
        return self._once(key, turn)

    def _said_before(self, note: str) -> bool:
        """Whether an earlier note today said much the same, to anyone."""
        words = set(re.findall(r"\w+", note.lower()))
        if any(len(words & w) > SAME_NOTE * len(words | w) for w in self.notes):
            return True
        self.notes.append(words)
        return False

    def tool(self, step: dict) -> None:
        name, result = step["tool_name"], step["tool_result"] or ""
        raw = json.loads(step["tool_args"] or "{}")
        call = clean_args(self.agent_id, name, raw)
        known = name != "web_fetch" or _seen_url(raw.get("url") or "", self.seen)
        lead, self.lead = self.lead, ""
        good = call and known and not FAILED.search(result[:200])
        kept = good and self.called(call, _receipt(call) or result, call != (name, raw), lead)
        said = None if kept else clean_say(lead)
        if said:  # its call is gone, so this is not an example of where to stop
            self._once(said, {"say": said, "cut": True})
        self.seen += result

    def thought(self, step: dict, acting: bool = False) -> None:
        """Words on their own, or those that came with the call logged right after them."""
        text = step["content"] or ""
        for call in prose_calls(self.agent_id, text):
            receipt = _receipt(call)
            if receipt:  # a search typed as prose has no result to go on from
                self.called(call, receipt, True)
        if acting:
            self.lead = clean_lead(text)
            return
        said = clean_say(text)
        if said:
            self._once(said, {"say": said})


def clean_steps(agent_id: str, steps: list[dict]) -> list[dict]:
    """An episode's steps as turns worth learning: {"say"} or {"call", "args", "result", "lead"}.

    A turn with both words and a call is logged as two steps, the words first.
    """
    day = _Day(agent_id)
    for step, after in zip(steps, [*steps[1:], {"kind": None}], strict=True):
        if step["kind"] == "thought":
            day.thought(step, acting=after["kind"] == "tool")
        elif step["kind"] == "tool":
            day.tool(step)
    return day.turns


def clean_turn(agent_id: str, message: dict, after: dict) -> dict | None:
    """A turn from a saved conversation, if it is a single call that worked."""
    calls = message.get("tool_calls") or []
    if len(calls) != 1 or after["role"] != "tool" or FAILED.search(after["content"][:200]):
        return None
    name, args = calls[0]["function"]["name"], dict(calls[0]["function"]["arguments"])
    if name in SCHEMAS:
        call = clean_args(agent_id, name, args)
        if not call:
            return None
        name, args = call
    call = {"function": {"name": name, "arguments": args}}
    lead = clean_lead(message.get("content") or "")
    return {"role": "assistant", "content": lead, "tool_calls": [call]}


def _receipt(call: tuple[str, dict]) -> str | None:
    """What a sending tool answers, for calls that never ran."""
    name, args = call
    if name == "write_message":
        return f"Message left for {args['to']}."
    if name == "share_to_discord":
        return "Shared. It appears in the Discord channel shortly."
    return None
