"""From a trained adapter to a model Ollama can run, and back out again when it is old."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import ollama

from src.landscapes.undergrowth.sleep import registry
from src.landscapes.undergrowth.sleep.base import (
    CONVERTER,
    CONVERTER_COMMIT,
    CONVERTER_FROM,
    KEEP_NIGHTS,
    SLEEP_DIR,
    BaseModel,
)


def _create(tag: str, modelfile: str) -> None:
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "Modelfile"
        path.write_text(modelfile)
        done = subprocess.run(
            ["ollama", "create", tag, "-f", str(path)], capture_output=True, text=True
        )
    if done.returncode:
        raise RuntimeError(f"ollama create {tag}: {done.stderr.strip()[-400:]}")


def installed() -> set[str]:
    return {m.model for m in ollama.list().models}


FETCH = "import sys; from huggingface_hub import hf_hub_download as get; print(get(*sys.argv[1:]))"


def _run_python(*args: str) -> str:
    done = subprocess.run([sys.executable, *args], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{args[0]}: {done.stderr.strip()[-400:]}")
    return done.stdout.strip()


def ensure_weights(base: BaseModel) -> None:
    """The language half of the training weights, cut out once."""
    if base.slim and not Path(base.weights).exists():
        script = str(Path(__file__).with_name("slim.py"))
        _run_python(script, base.hf, *base.slim, base.weights)


def ensure_converter() -> None:
    """llama.cpp's script that turns an adapter into a file Ollama reads, fetched once."""
    if CONVERTER.exists():
        return
    folder = CONVERTER.parent
    folder.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init", "-q"],
        ["fetch", "-q", "--depth", "1", CONVERTER_FROM, CONVERTER_COMMIT],
        ["checkout", "-q", "FETCH_HEAD"],
    ):
        subprocess.run(["git", "-C", str(folder), *args], check=True)


def _modelfile(base: BaseModel) -> str:
    """The base's own Modelfile, less what a synth has no use for."""
    if base.ollama.endswith(".gguf"):
        repo, file = base.ollama.rsplit("/", 1)
        found = _run_python("-c", FETCH, repo, file)
        return f"FROM {found}\nTEMPLATE {{{{ .Prompt }}}}\nRENDERER {base.speaks}\nPARSER {base.speaks}\n"
    source = re.split(r"^LICENSE ", ollama.show(base.ollama).modelfile, maxsplit=1, flags=re.M)[0]
    weights = re.findall(r"^FROM .+$", source, re.M)[0]
    if base.text_only:
        source = re.sub(r"^FROM .+\n", "", source, flags=re.M)
        source = f"{weights}\n{source}"
    extra = "".join(f"PARAMETER {p}\n" for p in base.parameters)
    return f"{source.rstrip()}\n{extra}"


def ensure_base(base: BaseModel) -> str:
    """The base with its template corrected, made again whenever the corrections change."""
    if not _corrected(base):
        modelfile = _modelfile(base)
        for old, new in base.template_fixes:
            if old not in modelfile:
                raise RuntimeError(f"{base.key}: the template no longer has the text to correct")
            modelfile = modelfile.replace(old, new)
        _create(base.tag, modelfile)
    return base.tag


def _corrected(base: BaseModel) -> bool:
    if base.tag not in installed():
        return False
    template = ollama.show(base.tag).template or ""
    return all(new in template for _, new in base.template_fixes)


def unload() -> None:
    """Free the GPU of whatever Ollama is holding."""
    for m in ollama.ps().models:
        ollama.generate(model=m.model, keep_alive=0)


def tag_for(agent_id: str, base: BaseModel, night: str) -> str:
    return f"synth-{agent_id.lower()}:{base.key}-{night}"


def _softened(adapter: Path, strength: float, into: Path) -> Path:
    """The adapter with its effect scaled down. The trained one is left whole, to train on from."""
    for f in adapter.iterdir():
        if f.is_file():
            (into / f.name).symlink_to(f.resolve())
    config = json.loads((adapter / "adapter_config.json").read_text())
    config["lora_alpha"] *= strength
    (into / "adapter_config.json").unlink()
    (into / "adapter_config.json").write_text(json.dumps(config))
    return into


def register(agent_id: str, base: BaseModel, night: str, adapter: Path) -> str:
    """Convert an adapter, at the strength synths wake with, and register it on top of the base.
    Ollama keeps its own copy, so the converted file is not left behind."""
    with TemporaryDirectory(dir=adapter.parent) as tmp:
        gguf = Path(tmp) / "adapter.gguf"
        (Path(tmp) / "soft").mkdir()
        soft = _softened(adapter, base.strength, Path(tmp) / "soft")
        cmd = [sys.executable, str(CONVERTER), str(soft), "--outfile", str(gguf)]
        if base.slim:
            cmd += ["--base", base.weights]
        done = subprocess.run(
            cmd, capture_output=True, text=True, env={**os.environ, "HF_HUB_OFFLINE": "1"}
        )
        if done.returncode:
            raise RuntimeError(f"adapter conversion: {done.stderr.strip()[-400:]}")
        tag = tag_for(agent_id, base, night)
        _create(tag, f"FROM {ensure_base(base)}\nADAPTER {gguf}\n")
    return tag


def prune(agent_id: str, keep: int = KEEP_NIGHTS) -> list[str]:
    """Drop all but the newest nights from Ollama; never the one a synth is using."""
    dated = re.compile(rf"^synth-{agent_id.lower()}:.+-(\d{{4}}-\d{{2}}-\d{{2}}(?:-\d+)?)$")
    nights = sorted(
        ((m.group(1), t) for t in installed() if (m := dated.match(t))),
        reverse=True,
    )
    in_use = registry.load().get(agent_id, {}).get("tag")
    old = [t for _, t in nights[keep:] if t != in_use]
    for tag in old:
        ollama.delete(tag)
        _drop_weights(agent_id, tag)
    return old


def _drop_weights(agent_id: str, tag: str) -> None:
    """The weights of a night that is no longer kept. Its examples and scores stay."""
    base, night = re.fullmatch(r".+?:(.+)-(\d{4}-\d{2}-\d{2}(?:-\d+)?)", tag).groups()
    folder = SLEEP_DIR / agent_id / f"{night}-{base}"
    shutil.rmtree(folder / "adapter", ignore_errors=True)
    (folder / "adapter.gguf").unlink(missing_ok=True)
