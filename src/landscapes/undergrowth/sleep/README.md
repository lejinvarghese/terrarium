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

# one synth's night; --no-wake trains and tests without attaching
PYTHONPATH=. .venv/bin/python -m src.landscapes.undergrowth.sleep.run --agent A005
```

| Step     | File          | What it does                                                                                                                                                                     |
| -------- | ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Gather   | `dataset.py`  | Rebuilds each turn from a snapshot of the store: explorations, chats, bar talk, good tool calls by the other synths, and generated walks. The live database is only read.        |
| Clean    | `clean.py`    | Turns calls typed as prose into calls, recipients into plain ids, and drops failures, guessed links, repeats and promises to act.                                                |
| Render   | `render.py`   | Has Ollama render every example, so training text is exactly what the model sees at run time.                                                                                    |
| Train    | `train.py`    | QLoRA with Accelerate and PEFT in `.venv-sleep`, holding the GPU lock.                                                                                                           |
| Register | `serve.py`    | Converts the adapter to GGUF and adds it to Ollama as `synth-<id>:<base>-<date>`. Keeps the last seven nights.                                                                   |
| Test     | `evaluate.py` | Compares the new model with the synth's current one on tool use, including replays of real moments when a synth got a call wrong. Those episodes are never trained on.           |
| Wake     | `registry.py` | Records the model each synth runs on. `model_for(agent_id)` is what exploring, walking, chatting and the bar ask; a synth with no LoRA for the current base gets the plain base. |

After the test, `quiz.py` asks basic questions about the Undergrowth to the plain base and to the
LoRA, both with the context a live chat has, and writes the answers side by side to `quiz.md`. It is
there to be read; it does not decide whether a synth wakes on the LoRA.

Everything a night produces is in `data/sleep/<agent>/<date>/`.

Each night learns from two streams, shuffled together:

- **Turns** (`dataset.py`): one move at a time, with only the synth's own part scored. This is what
  sharpens tool calling.
- **Memories**: everything the synth went through, with every token scored. Explorations are whole
  transcripts with each tool call in its corrected form; evenings, notes, chats, walks and the
  landscape are plain text (`journey.py`).

A call the cleaning step cannot put right is dropped from both.

**Changing the base model:** add a profile to `BASES` in `base.py`, point `DEFAULT_BASE` and
`config.MODEL_NAME` at it, and run each synth again. Examples are stored as plain messages, and a
LoRA made for another base is ignored.
