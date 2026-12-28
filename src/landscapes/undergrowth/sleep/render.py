"""Examples to exact training text.

Ollama itself renders every prompt, so training text matches, character for
character, what the model is shown when the synth runs, whichever base is in use.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from src.landscapes.undergrowth.sleep.base import BaseModel

URL = "http://localhost:11434/api/chat"
WORKERS = 8
ESCAPES = {"\\u003c": "<", "\\u003e": ">", "\\u0026": "&"}


def _rendered(client: httpx.Client, model: str, messages: list[dict], tools: list) -> str:
    body = {"model": model, "messages": messages, "stream": False, "_debug_render_only": True}
    body["options"] = {"num_ctx": 8192}
    if tools:
        body["tools"] = tools
    reply = client.post(URL, json=body)
    reply.raise_for_status()
    return reply.json()["_debug_info"]["rendered_template"]


def render(client: httpx.Client, base: BaseModel, example: dict) -> dict:
    """The prompt, and what the synth should add to it."""
    messages, tools = example["messages"], example["tools"]
    prompt = _rendered(client, base.tag, messages, tools)
    whole = _rendered(client, base.tag, [*messages, example["target"]], tools)
    if not whole.startswith(prompt):
        raise ValueError(f"{base.key}: the template rewrites the prompt once a reply is added")
    completion = whole[len(prompt) :]
    for escaped, char in ESCAPES.items():
        completion = completion.replace(escaped, char)
    if not completion.endswith(base.eos):
        completion += base.eos
    return {"prompt": prompt, "completion": completion}


def render_file(base: BaseModel, examples: list[dict], path: Path) -> None:
    keep = ("synth", "source", "split")
    with httpx.Client(timeout=60) as client, ThreadPoolExecutor(WORKERS) as pool:
        texts = list(pool.map(lambda e: render(client, base, e), examples))
    with path.open("w") as fh:
        for e, text in zip(examples, texts, strict=True):
            row = {**text, **{k: e[k] for k in keep}}
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
