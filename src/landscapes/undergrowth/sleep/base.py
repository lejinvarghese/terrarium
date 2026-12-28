"""Everything that depends on which base model the synths run on.

Datasets are stored as plain messages, so moving to another base means adding a
profile here and rebuilding the LoRAs; nothing upstream changes. Kept free of
project imports because the trainer runs in its own environment.
"""

from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SLEEP_DIR = ROOT / "data" / "sleep"
TRAIN_PYTHON = ROOT / ".venv-sleep" / "bin" / "python"
CONVERTER = SLEEP_DIR / "llama.cpp" / "convert_lora_to_gguf.py"
KEEP_NIGHTS = 7
ATTENTION = ("q_proj", "k_proj", "v_proj", "o_proj")
MLP = ("gate_proj", "up_proj", "down_proj")


@dataclass(frozen=True)
class BaseModel:
    key: str  # short name, used in paths and Ollama tags
    ollama: str  # the model as pulled from Ollama
    hf: str  # the same weights on Hugging Face, for training
    turn_start: str  # what every turn of a conversation opens with
    reply_start: str  # what the synth's own turns open with
    eos: str  # what ends an assistant turn
    doc_end: str  # what ends a plain document
    template_fix: tuple[str, str] | None = None  # (old, new) in Ollama's template
    text_only: bool = False  # leave out the part that reads pictures, to save its memory
    parameters: tuple[str, ...] = ()  # Ollama defaults to set, beyond those each call passes
    max_tokens: int = 3072
    rank: int = 16
    alpha: int = 32
    dropout: float = 0.05
    targets: tuple[str, ...] = (*ATTENTION, *MLP)

    @property
    def tag(self) -> str:
        """The base as the synths run it, with its template corrected."""
        return f"synth-base:{self.key}"

    def as_dict(self) -> dict:
        return asdict(self)


BASES = {
    "qwen2.5-3b": BaseModel(
        key="qwen2.5-3b",
        ollama="qwen2.5:3b",
        hf="Qwen/Qwen2.5-3B-Instruct",
        turn_start="<|im_start|>",
        reply_start="<|im_start|>assistant\n",
        eos="<|im_end|>",
        doc_end="<|endoftext|>",
        # The stock template prints each tool as an internal struct instead of JSON.
        template_fix=('"function": {{ .Function }}}', '"function": {{ json .Function }}}'),
    ),
    "qwen3.5-4b": BaseModel(
        key="qwen3.5-4b",
        ollama="qwen3.5:4b",
        hf="Qwen/Qwen3.5-4B",
        turn_start="<|im_start|>",
        reply_start="<|im_start|>assistant\n",
        eos="<|im_end|>",
        doc_end="<|endoftext|>",
        text_only=True,
        max_tokens=2800,
        # Three layers in four use linear attention, whose projections have their own names.
        targets=(*ATTENTION, *MLP, "in_proj_qkv", "out_proj"),
    ),
}
DEFAULT_BASE = "qwen2.5-3b"
