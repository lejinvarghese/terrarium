#!/usr/bin/env python3
"""QLoRA on one small GPU, over two streams: turns, where only the synth's own part is
scored, and memories, where every token is. Runs in a process of its own,
so its memory is all given back.

The base stays on the GPU in 4-bit. Checkpointed activations wait in CPU memory
(--offload), and the vocabulary projection, the largest single tensor in a step,
is computed only for the tokens being learned.
"""

import argparse
import ctypes
import json
import math
import os
import random
import signal
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from statistics import mean

os.environ["USE_HUB_KERNELS"] = "NO"  # never fetch compiled code while the house sleeps
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import torch  # noqa: E402
from accelerate import Accelerator  # noqa: E402
from peft import LoraConfig, PeftModel, get_peft_model  # noqa: E402
from torch.utils.checkpoint import checkpoint  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig  # noqa: E402
from transformers.integrations import sdpa_attention  # noqa: E402

FULL_NIGHT = 600  # fewer examples than this are gone over again, to give a night enough practice
MOST_PASSES = 3
SLICE = 96  # tokens scored at once


def load_rows(
    path: Path, tok, max_tokens: int, bos: str = ""
) -> tuple[list[dict], list[dict], int]:
    train, held, skipped = [], [], 0
    for line in path.open():
        row = json.loads(line)
        opening = "prompt" if row["prompt"] else "completion"
        row[opening] = bos + row[opening].removeprefix(bos)
        prompt = tok(row["prompt"], add_special_tokens=False)["input_ids"]
        reply = tok(row["completion"], add_special_tokens=False)["input_ids"]
        if len(prompt) + len(reply) > max_tokens:
            skipped += 1
            continue
        if not prompt:  # a memory is learned whole; its first token has nothing to follow
            prompt, reply = reply[:1], reply[1:]
        kind = "memory" if row["source"].startswith("memory") else "tools"
        kept = {"prompt": prompt, "reply": reply, "kind": kind}
        (train if row["split"] == "train" else held).append(kept)
    return train, held, skipped


def ready_to_train(model) -> None:
    """Freeze the base and keep its small layers in 32 bits, which training needs to stay stable.

    The vocabulary table stays in 16: it is not trained, and widening it even for a moment
    takes more than a 6 GB card has left.
    """
    tables = {id(t.weight) for t in (model.get_input_embeddings(), model.get_output_embeddings())}
    for p in model.parameters():
        p.requires_grad = False
        if p.dtype == torch.float16 and id(p) not in tables:
            p.data = p.data.float()
    model.enable_input_require_grads()
    model.gradient_checkpointing_enable({"use_reentrant": False})


def spread_shared_heads() -> None:
    """Copy shared key and value heads out to every query head before attention.

    PyTorch attends over shared heads directly only with its flash kernel, which cards
    before the RTX 30 series lack. Without it, it falls back to one that builds the whole
    length-by-length table; spread out, the memory-efficient kernel does the same sum.
    """
    if torch.cuda.get_device_capability() < (8, 0):
        sdpa_attention.use_gqa_in_sdpa = lambda *_, **__: False


def load_model(cfg: dict, start: Path | None = None):
    """The base with a new LoRA on it, or with the one to go on from."""
    spread_shared_heads()
    quant = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.float16,
    )
    model = AutoModelForCausalLM.from_pretrained(
        cfg["weights"], quantization_config=quant, device_map={"": 0}, dtype=torch.float16
    )
    model.config.use_cache = False
    ready_to_train(model)
    if start:
        model = PeftModel.from_pretrained(model, str(start), is_trainable=True)
    else:
        lora = LoraConfig(
            r=cfg["rank"],
            lora_alpha=cfg["alpha"],
            lora_dropout=cfg["dropout"],
            target_modules=list(cfg["targets"]),
            task_type="CAUSAL_LM",
        )
        model = get_peft_model(model, lora)
    for p in model.parameters():
        if p.requires_grad:
            p.data = p.data.float()
    return model


@torch.no_grad()
def blend(params: list[torch.Tensor], before: list[torch.Tensor], share: float) -> None:
    """Soup: each weight moves only `share` of the way the night took it."""
    for p, old in zip(params, before, strict=True):
        p.copy_(torch.lerp(old.to(p.device), p, share))


def slice_loss(head, hidden: torch.Tensor, wanted: torch.Tensor) -> torch.Tensor:
    return torch.nn.functional.cross_entropy(head(hidden).float(), wanted, reduction="sum")


def reply_loss(model, row: dict) -> torch.Tensor:
    """Mean loss over the reply, scored a slice at a time.

    Scores over the whole vocabulary are the largest thing in a step; a slice's are
    dropped once used and worked out again on the way back.
    """
    lm = model.get_base_model()
    ids = torch.tensor([row["prompt"] + row["reply"]], device="cuda")
    n = len(row["reply"])
    seen = lm.model(input_ids=ids, attention_mask=torch.ones_like(ids)).last_hidden_state
    pairs = zip(seen[0, -n - 1 : -1].split(SLICE), ids[0, -n:].split(SLICE), strict=True)
    return sum(checkpoint(slice_loss, lm.lm_head, h, w, use_reentrant=False) for h, w in pairs) / n


@torch.no_grad()
def held_loss(model, rows: list[dict]) -> dict[str, float]:
    """Loss on examples never trained on, for each of the two streams."""
    model.eval()
    with torch.autocast("cuda", dtype=torch.float16):
        losses = [(r["kind"], reply_loss(model, r).item()) for r in rows]
    model.train()
    return {
        kind: round(mean([x for k, x in losses if k == kind]), 3) for kind in {k for k, _ in losses}
    }


def arguments() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base", type=json.loads, required=True, help="BaseModel as JSON")
    ap.add_argument("--start", type=Path, help="an earlier night's adapter to go on from")
    ap.add_argument("--steps", type=int, help="optimizer steps; a full night if not given")
    ap.add_argument("--accumulate", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--clip", type=float, default=0.5)
    ap.add_argument("--minutes", type=float, default=30, help="stop training after this long")
    ap.add_argument("--offload", action="store_true", help="keep activations in CPU memory")
    return ap.parse_args()


def night_steps(examples: int, accumulate: int) -> int:
    """Everything at least once, and little data gone over again."""
    return math.ceil(max(examples, min(FULL_NIGHT, MOST_PASSES * examples)) / accumulate)


def schedule(steps: int):
    """Learning rate over the run: a short warm-up, then a cosine down to nothing."""
    warmup = max(1, steps // 10)
    return lambda s: min((s + 1) / warmup, 0.5 * (1 + math.cos(math.pi * min(1, s / steps))))


def forever(rows: list[dict], rng: random.Random):
    while True:
        yield from rng.sample(rows, len(rows))


def saved_where(offload: bool):
    if offload:
        return torch.autograd.graph.save_on_cpu(pin_memory=True)
    return nullcontext()


class Trainer:
    """The training loop and its log."""

    def __init__(self, args: argparse.Namespace, model):
        self.args = args
        self.acc = Accelerator(mixed_precision="fp16", gradient_accumulation_steps=args.accumulate)
        self.params = [p for p in model.parameters() if p.requires_grad]
        opt = torch.optim.AdamW(self.params, lr=args.lr, weight_decay=0.01)
        self.rate = torch.optim.lr_scheduler.LambdaLR(opt, schedule(args.steps))
        self.model, self.opt = self.acc.prepare(model, opt)
        self.model.train()
        self.step, self.start = 0, time.time()
        self.recent: list[float] = []
        self.log: list[dict] = []

    def learn(self, row: dict) -> None:
        with self.acc.accumulate(self.model):
            with saved_where(self.args.offload), self.acc.autocast():
                loss = reply_loss(self.model, row)
            self.acc.backward(loss)
            self.recent.append(loss.item())
            if self.acc.sync_gradients:
                self.acc.clip_grad_norm_(self.params, self.args.clip)
            self.opt.step()
            self.opt.zero_grad()
        if self.acc.sync_gradients:
            self._stepped()

    def _stepped(self) -> None:
        if not self.opt.step_was_skipped:
            self.rate.step()
        self.step += 1
        if self.step % 5 == 0 or self.step == 1:
            loss = sum(self.recent) / len(self.recent)
            pace = (time.time() - self.start) / self.step
            print(
                f"step {self.step} loss {loss:.3f} {pace:.1f}s/step peak {peak_gb()}GB", flush=True
            )
            self.log.append({"step": self.step, "loss": round(loss, 4)})
            self.recent = []

    def try_heaviest(self, rows: list[dict]) -> None:
        """The largest examples first, for nothing: a night that cannot fit ends at once."""
        longest = max(rows, key=lambda r: len(r["prompt"]) + len(r["reply"]))
        for row in (longest, max(rows, key=lambda r: len(r["reply"]))):
            with saved_where(self.args.offload), self.acc.autocast():
                loss = reply_loss(self.model, row)
            loss.backward()
            self.opt.zero_grad()
        print(f"heaviest examples fit, peak {peak_gb()}GB", flush=True)

    def run(self, rows: list[dict]) -> None:
        self.start = time.time()
        for row in forever(rows, random.Random(0)):
            late = time.time() - self.start > self.args.minutes * 60
            if self.step >= self.args.steps or late:
                return
            self.learn(row)


def peak_gb() -> float:
    return round(torch.cuda.max_memory_allocated() / 2**30, 2)


def leave_with_parent() -> None:
    """End when the runner does. It holds the GPU lock, so outliving it would mean
    training on a card that everyone else believes is free."""
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


def main() -> None:
    args = arguments()
    leave_with_parent()
    torch.manual_seed(0)
    tok = AutoTokenizer.from_pretrained(args.base["weights"])
    train, held, skipped = load_rows(args.data, tok, args.base["max_tokens"], args.base["bos"])
    print(f"{len(train)} train, {len(held)} held, {skipped} too long", flush=True)

    once = math.ceil(len(train) / args.accumulate)
    args.steps = args.steps or (once if args.start else night_steps(len(train), args.accumulate))

    trainer = Trainer(args, load_model(args.base, args.start))
    earlier = [p.detach().cpu().clone() for p in trainer.params] if args.start else []
    trainer.try_heaviest(train)
    before = held_loss(trainer.model, held)
    trainer.run(train)
    seconds = round(time.time() - trainer.start)
    if args.start:
        blend(trainer.params, earlier, args.base["blend"])
    after = held_loss(trainer.model, held)

    args.out.mkdir(parents=True, exist_ok=True)
    trainer.acc.unwrap_model(trainer.model).save_pretrained(args.out)
    report = {
        "start": str(args.start) if args.start else None,
        "steps": trainer.step,
        "seconds": seconds,
        "examples": len(train),
        "held_before": before,
        "held_after": after,
        "peak_gb": peak_gb(),
        "log": trainer.log,
    }
    (args.out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "log"}), flush=True)


if __name__ == "__main__":
    main()
