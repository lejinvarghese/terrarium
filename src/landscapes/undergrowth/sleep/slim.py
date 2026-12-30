#!/usr/bin/env python3
"""The language half of a model that also sees, as a model of its own.

Runs in a process of its own. Leaves out the vision weights so they take no memory in training,
and so the trained adapter names the layers a plain text model has.
"""

import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import snapshot_download
from safetensors import safe_open
from safetensors.torch import save_file

KEPT = ("tokenizer.json", "tokenizer_config.json", "chat_template.jinja", "generation_config.json")


def slim(repo: str, prefix: str, architecture: str, out: Path) -> None:
    source = Path(snapshot_download(repo, allow_patterns=["*.json", "*.safetensors", "*.jinja"]))
    part = out.with_name(out.name + ".part")
    part.mkdir(parents=True, exist_ok=True)
    weights = {}
    for file in sorted(source.glob("*.safetensors")):
        with safe_open(file, framework="pt") as f:
            names = [n for n in f.keys() if n.startswith(prefix)]  # noqa: SIM118 - not a dict
            weights |= {"model." + n.removeprefix(prefix): f.get_tensor(n) for n in names}
    save_file(weights, part / "model.safetensors", metadata={"format": "pt"})
    whole = json.loads((source / "config.json").read_text())
    config = {**whole["text_config"], "architectures": [architecture], "dtype": whole["dtype"]}
    (part / "config.json").write_text(json.dumps(config, indent=2))
    for name in KEPT:
        if (source / name).exists():
            shutil.copy(source / name, part / name)
    part.rename(out)  # a half-written model is never mistaken for a whole one


if __name__ == "__main__":
    slim(*sys.argv[1:4], Path(sys.argv[4]))
