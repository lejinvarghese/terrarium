# Sleep

A synth's nightly training: its days become a LoRA, and it wakes on the result.

```bash
# once: the training environment, the base weights and the adapter converter
uv venv --python 3.12 .venv-sleep
VIRTUAL_ENV=$PWD/.venv-sleep uv pip install --index-strategy unsafe-best-match \
  --extra-index-url https://download.pytorch.org/whl/cu126 \
  'torch==2.7.1+cu126' transformers accelerate peft bitsandbytes safetensors sentencepiece
uvx --from huggingface_hub hf download Qwen/Qwen2.5-3B-Instruct
git clone --depth 1 https://github.com/ggml-org/llama.cpp data/sleep/llama.cpp

# every synth, one after another, until 05:30; this is what the schedule runs at 23:00
PYTHONPATH=. .venv/bin/python -m src.landscapes.undergrowth.sleep.nightly

# one synth's night; --no-wake trains and tests without attaching
PYTHONPATH=. .venv/bin/python -m src.landscapes.undergrowth.sleep.run --agent A005
```

| Step     | File          | What it does                                                                                                                                                                     |
| -------- | ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Gather   | `dataset.py`  | Rebuilds each turn from a snapshot of the store: explorations, chats, bar talk, good tool calls by the other synths, and generated walks. The live database is only read.        |
| Clean    | `clean.py`    | Turns calls typed as prose into calls, recipients into plain names, and drops failures, guessed links, repeats and promises to act.                                              |
| Render   | `render.py`   | Has Ollama render every example, so training text is exactly what the model sees at run time.                                                                                    |
| Train    | `train.py`    | QLoRA with Accelerate and PEFT in `.venv-sleep`, holding the GPU lock.                                                                                                           |
| Register | `serve.py`    | Converts the adapter to GGUF and adds it to Ollama as `synth-<id>:<base>-<date>`. Keeps the last seven nights.                                                                   |
| Test     | `evaluate.py` | Compares the new model with the plain base on tool use, including replays of real moments when a synth got a call wrong. Those episodes are never trained on.                    |
| Wake     | `registry.py` | Records the model each synth runs on. `model_for(agent_id)` is what exploring, walking, chatting and the bar ask; a synth with no LoRA for the current base gets the plain base. |

After the test, `quiz.py` asks basic questions about the Undergrowth to the plain base and to the
LoRA, both with the context a live chat has, and writes the answers side by side to `quiz.md`.

A synth wakes with its LoRA at half strength (`strength` in `base.py`): it keeps what it learned about
its world while its tool use and habits stay close to the plain base. The trained adapter is kept whole.

A synth wakes on its latest LoRA, whether or not it scores better. It is held back only when the test
shows it clearly worse than the plain base or the LoRA it runs on now (`harm` in `evaluate.py`); the synth then keeps the LoRA it
had, or goes back to the plain base if that LoRA now tests clearly worse too. The multiple choice in the quiz is
the measure of what it knows; it decides nothing.

A synth's first night goes over everything it has lived once, and a short history up to three
times, to make about 600 examples. Every later night goes on from the LoRA it runs on, with all
that is new and a different handful of older things (`NIGHT` in `dataset.py`), and the result is
mixed half and half with where it began (`blend` in `base.py`). `--scratch` starts over.

Each night only the new LoRA is tested. It is compared with the scores the LoRA before it got on its
own night, and with the plain base's, which are taken again once a month or when the brief or the
tools change. The quiz decides nothing and is held once a week. While a LoRA
trains, the synths answer on Discord that they are asleep. Every night's scores are added to `data/sleep/<agent>/history.jsonl`, for
both the LoRA and the plain base, so progress can be followed over months.

Everything a night produces is in `data/sleep/<agent>/<date>-<base>/`.

Each night learns from two streams, shuffled together:

- **Turns** (`dataset.py`): one move at a time, with only the synth's own part scored. This is what
  sharpens tool calling.
- **Memories**: everything the synth went through, with every token scored. Explorations are whole
  transcripts with each tool call in its corrected form; evenings, notes, chats, walks and the
  landscape are plain text (`journey.py`).

A call the cleaning step cannot put right is dropped from both. Words and a call made in one turn are
logged as two steps, and are put back together. Acts a synth seldom does are repeated until each is
practised at least a quarter as often as the commonest; nothing it lived is left out.

**Changing the base model:** add a profile to `BASES` in `base.py`, point `DEFAULT_BASE` and
`config.MODEL_NAME` at it, and run each synth again. Examples are stored as plain messages, and a
LoRA made for another base is ignored.

**The bases:** synths run on Qwen2.5 3B, and Qwen3.5 4B is the planned next one. `--base qwen3.5-4b`
tries a night on it without attaching anything. `slim.py` extracts the language half of a
vision-language base, which LFM2.5 needs. `facts.py` retells the core facts of the landscape in
varied wording each night.
