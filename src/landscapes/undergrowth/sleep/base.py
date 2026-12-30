"""Everything that depends on which base model the synths run on.

Datasets are stored as plain messages, so moving to another base means adding a
profile here and rebuilding the LoRAs; nothing upstream changes. Kept free of
project imports, which the trainer has no use for.
"""

from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SLEEP_DIR = ROOT / "data" / "sleep"
CONVERTER = SLEEP_DIR / "llama.cpp" / "convert_lora_to_gguf.py"
CONVERTER_FROM = "https://github.com/ggml-org/llama.cpp"
CONVERTER_COMMIT = "96585a55b40f7262bffabb0093e13ed3de24f4e7"
KEEP_NIGHTS = 7
ATTENTION = ("q_proj", "k_proj", "v_proj", "o_proj")
MLP = ("gate_proj", "up_proj", "down_proj")


@dataclass(frozen=True)
class BaseModel:
    key: str  # short name, used in paths and Ollama tags
    ollama: str  # the model as pulled from Ollama, or "repo/file.gguf" on Hugging Face
    hf: str  # the same weights on Hugging Face, for training
    turn_start: str  # what every turn of a conversation opens with
    reply_start: str  # what the synth's own turns open with
    eos: str  # what ends an assistant turn
    doc_end: str  # what ends a plain document
    bos: str = ""  # what the runner puts before everything, unasked
    speaks: str = ""  # Ollama's name for its chat format, for a file that does not say
    slim: tuple[str, str] | None = None  # (weight prefix, architecture) of its language half
    template_fixes: tuple[tuple[str, str], ...] = ()  # (old, new) in Ollama's template
    text_only: bool = False  # leave out the part that reads pictures, to save its memory
    parameters: tuple[str, ...] = ()  # Ollama defaults to set, beyond those each call passes
    max_tokens: int = 4096
    rank: int = 16
    alpha: int = 32
    dropout: float = 0.05
    blend: float = 0.5  # how much of a night is kept when it is mixed with the LoRA it began from
    strength: float = 0.5  # how much of what was trained a synth wakes with
    targets: tuple[str, ...] = (*ATTENTION, *MLP)

    @property
    def weights(self) -> str:
        """What the trainer loads: the published weights, or their language half on disk."""
        return str(SLEEP_DIR / "bases" / self.key) if self.slim else self.hf

    @property
    def tag(self) -> str:
        """The base as the synths run it, with its template corrected."""
        return f"synth-base:{self.key}"

    def as_dict(self) -> dict:
        return {**asdict(self), "weights": self.weights}


BASES = {
    "qwen2.5-3b": BaseModel(
        key="qwen2.5-3b",
        ollama="qwen2.5:3b",
        hf="Qwen/Qwen2.5-3B-Instruct",
        turn_start="<|im_start|>",
        reply_start="<|im_start|>assistant\n",
        eos="<|im_end|>",
        doc_end="<|endoftext|>",
        template_fixes=(
            # The stock template prints each tool as an internal struct instead of JSON.
            ('"function": {{ .Function }}}', '"function": {{ json .Function }}}'),
            # It also leaves a call out of the conversation when the same turn has any text,
            # so a synth cannot see what it already did. Laid out as Qwen's own template does.
            (
                "{{ if .Content }}{{ .Content }}\n{{- else if .ToolCalls }}<tool_call>\n",
                "{{ $calls := .ToolCalls }}{{ if .Content }}{{ .Content }}{{ if $calls }}\n"
                "{{ end }}{{ end }}\n{{- if .ToolCalls }}<tool_call>\n",
            ),
        ),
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
    "lfm2.5-3b": BaseModel(
        key="lfm2.5-3b",
        ollama="LiquidAI/LFM2.5-VL-3B-GGUF/LFM2.5-VL-3B-Q4_K_M.gguf",
        hf="LiquidAI/LFM2.5-VL-3B",
        turn_start="<|im_start|>",
        reply_start="<|im_start|>assistant\n",
        eos="<|im_end|>",
        doc_end="<|im_end|>",
        bos="<|startoftext|>",
        speaks="lfm2",
        slim=("model.language_model.", "Lfm2ForCausalLM"),
        # Most layers are short convolutions, with a projection on either side.
        targets=("q_proj", "k_proj", "v_proj", "out_proj", "in_proj", "w1", "w2", "w3"),
    ),
}
DEFAULT_BASE = "qwen2.5-3b"
