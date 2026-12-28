"""Examples to exact training text.

Ollama itself renders every prompt, so training text matches, character for
character, what the model is shown when the synth runs, whichever base is in use.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from src.core.gpu_lock import gpu_lock
from src.landscapes.undergrowth.config import THINK
from src.landscapes.undergrowth.sleep.base import BaseModel
from src.landscapes.undergrowth.sleep.journey import CHUNK_CHARS

URL = "http://localhost:11434/api/chat"
WORKERS = 8
NO_THOUGHT = re.compile(r"<think>\s*</think>\s*")  # how a model that can reason is told not to
ESCAPES = {"\\u003c": "<", "\\u003e": ">", "\\u0026": "&"}


def _rendered(client: httpx.Client, model: str, messages: list[dict], tools: list) -> str:
    body = {"model": model, "messages": messages, "stream": False}
    body |= {"_debug_render_only": True, "think": THINK, "options": {"num_ctx": 8192}}
    if tools:
        body["tools"] = tools
    reply = client.post(URL, json=body)
    reply.raise_for_status()
    return reply.json()["_debug_info"]["rendered_template"]


def _unescaped(text: str) -> str:
    for escaped, char in ESCAPES.items():
        text = text.replace(escaped, char)
    return text


def _reply_at(base: BaseModel, whole: str) -> int:
    return whole.rindex(base.reply_start) + len(base.reply_start)


def _turn(client: httpx.Client, base: BaseModel, example: dict) -> dict:
    """The prompt, and what the synth should add to it."""
    messages, tools = example["messages"], example["tools"]
    prompt = _rendered(client, base.tag, messages, tools)
    whole = _rendered(client, base.tag, [*messages, example["target"]], tools)
    completion = _unescaped(NO_THOUGHT.sub("", whole[_reply_at(base, whole) :]))
    if not NO_THOUGHT.sub("", prompt).endswith(base.reply_start):
        raise ValueError(f"{base.key}: a prompt does not end where the synth's turn begins")
    return {"prompt": prompt, "completion": completion.removesuffix(base.eos) + base.eos}


def _transcript(client: httpx.Client, base: BaseModel, example: dict) -> list[dict]:
    """A whole exploration in the model's own format, in pieces that break between turns.

    The standing instructions are left out: they are the same every day and the turn
    examples already show them.
    """
    messages = example["transcript"]
    whole = _rendered(client, base.tag, messages, example["tools"])
    whole = NO_THOUGHT.sub("", _unescaped(whole))
    whole = whole[whole.rindex(base.turn_start, 0, whole.index(messages[1]["content"])) :]
    chunks = [""]
    for turn in whole.split(base.turn_start)[1:]:
        if chunks[-1] and len(chunks[-1]) + len(turn) > CHUNK_CHARS:
            chunks.append("")
        chunks[-1] += base.turn_start + turn
    chunks[-1] = chunks[-1].removesuffix(base.eos) + base.eos
    return [{"prompt": "", "completion": c} for c in chunks]


def render(client: httpx.Client, base: BaseModel, example: dict) -> list[dict]:
    """An example as training rows. A row without a prompt has every token scored."""
    if "text" in example:
        text = example["text"] + base.doc_end * example["ends"]
        return [{"prompt": "", "completion": text}]
    if "transcript" in example:
        return _transcript(client, base, example)
    return [_turn(client, base, example)]


def render_file(base: BaseModel, examples: list[dict], path: Path) -> None:
    keep = ("synth", "source", "split")
    # Ollama loads the model to render, so this must not overlap with anything on the GPU.
    with gpu_lock(), httpx.Client(timeout=60) as client, ThreadPoolExecutor(WORKERS) as pool:
        rendered = list(pool.map(lambda e: render(client, base, e), examples))
    with path.open("w") as fh:
        for e, rows in zip(examples, rendered, strict=True):
            for row in rows:
                fh.write(json.dumps({**row, **{k: e[k] for k in keep}}, ensure_ascii=False) + "\n")
