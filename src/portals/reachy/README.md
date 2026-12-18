# Reachy Bridge

Lets Terrarium speak and gesture through a Reachy Mini (Wireless).

```
dev reachy ───────┐
Telegram /reachy ─┼─► client.py ──HTTP + token──► bridge.py (runs ON the robot)
MCP reachy_say  ──┘        │                          ├─► local_voice.py (Piper) ─┐
(Cassia, Casper, ...)      │ cloud voice only:        └─► robot.py ◄──────────────┘
                           └─► speech.py (Gemini/OpenAI) ─► /play (audio)   │
                                                                speaker + antennas + head
```

## Commands

### Terminal

| Command                                    | What it does                                         |
| ------------------------------------------ | ---------------------------------------------------- |
| `dev reachy say "text"`                    | Speak the text (Casper's voice by default)           |
| `dev reachy say -p cassia -e happy "text"` | Choose a persona's voice (`-p`) and a gesture (`-e`) |
| `echo "text" \| dev reachy say -`          | Speak text read from stdin                           |
| `dev reachy emote nod`                     | Gesture only                                         |
| `dev reachy status`                        | Bridge reachable? Robot connected? Anything queued?  |
| `dev up` / `dev down` / `dev status`       | Includes the `reachy` service (see below)            |
| `dev attach reachy`                        | Watch the bridge health, printed every minute        |

Gestures: `happy`, `curious`, `nod`, `shake`, `listening`, `idle`.

### Telegram

Only the household chat IDs can use these (`TELEGRAM_CHAT_ID`, `DANIELLE_TELEGRAM_CHAT_ID`, or
`REACHY_ALLOWED_USER_IDS`). `/reachy` appears in the `/` menu only for those chats.

| Command              | What it does                                          |
| -------------------- | ----------------------------------------------------- |
| `/reachy on`         | Speak every reply from the current bot through Reachy |
| `/reachy off`        | Stop speaking replies                                 |
| `/reachy say <text>` | Speak once                                            |
| `/reachy status`     | Bridge status and whether voice mode is on            |

### Agents (MCP tools)

- `reachy_say(text, persona, emotion?)`: speak aloud. Keep it to a few plain sentences.
- `reachy_emote(emotion)`: gesture without speaking.

Cassia and Casper have both tools and a short usage note in their prompts. To give another agent a
voice, add `mcp__terrarium__reachy_say` and `mcp__terrarium__reachy_emote` to its `tools:` line in
`.claude/agents/<name>.md`.

## Voices

The default is **Piper, running on the robot**: no network call, no API key, no quota. Speech starts
within about a second because each sentence plays as soon as it is generated. Text is cleaned first
(markdown, links, code and emoji removed; long text trimmed at a sentence boundary).

| Persona               | Piper voice (default)       | Gemini voice (opt-in) |
| --------------------- | --------------------------- | --------------------- |
| casper                | en_GB-northern_english_male | Puck                  |
| cassia                | en_US-amy                   | Kore                  |
| pepper                | en_GB-alba                  | Zephyr                |
| nyx                   | en_US-ryan                  | Charon                |
| sage                  | en_GB-alba                  | Sulafat               |
| freya                 | en_US-amy                   | Fenrir                |
| nigella               | en_GB-alba                  | Leda                  |
| anya                  | en_US-amy                   | Aoede                 |
| anyone else (default) | en_GB-northern_english_male | Kore                  |

Set `REACHY_TTS_PROVIDER` in `.env` to choose where speech is generated:

- `piper` (default): on the robot, as above.
- `gemini`: generated on this machine with `GEMINI_API_KEY` and sent to the robot as audio. Sounds
  more natural, but the free tier allows about 10 requests per day and latency varies (2 to 30 seconds).
- `openai`: same path with `OPENAI_API_KEY` (needs account credit).

If a cloud voice fails for any reason, the message is spoken with the local Piper voice instead.
Voices are chosen per persona within one provider; you cannot mix providers per persona.

Piper voice files live on the robot in `~/terrarium-reachy/voices/`. Any `en_*` voice from
`rhasspy/piper-voices` on Hugging Face works; add its `.onnx` and `.onnx.json`, then map it in
`PERSONA_VOICES` in `local_voice.py`.

## Setup and operation

The bridge (`bridge.py`, `robot.py`, `local_voice.py`, `emotions.py`) runs on the robot as the user
service `reachy-bridge`, installed in `~/terrarium-reachy`. It listens on port 8770 and needs the bearer
token in `~/terrarium-reachy/.env`. Piper is installed in `~/terrarium-reachy/lib` (on the service's
`PYTHONPATH`), so the robot's own Python environment is untouched.

Terrarium side, in `.env`:

```
REACHY_BRIDGE_URL=http://reachy-mini.local:8770
REACHY_BRIDGE_TOKEN=...            # same value as on the robot
REACHY_SSH_HOST=pollen@reachy-mini.local   # optional, used for deploys
REACHY_TTS_PROVIDER=piper          # optional: piper | gemini | openai
```

`dev up` runs `scripts/start_reachy.sh`, which copies the bridge files to the robot over SSH (key auth),
restarts the service, and prints its health every minute. Run it after changing any file in this folder
that runs on the robot. The Telegram bot and the MCP server must be restarted to pick up changes to
`client.py`, `speech.py`, or `.env`.

On the robot, the bridge enables the motors itself. The daemon starts with motors disabled, and a robot
in that state accepts movement commands and ignores them.

## Troubleshooting

| Symptom                                 | Check                                                                                                                                                                                                                                                                             |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Gesture does nothing                    | Motors disabled: `curl reachy-mini.local:8000/api/motors/status`. The bridge enables them on start and before each gesture.                                                                                                                                                       |
| Speech is silent but accepted           | Volume: `curl reachy-mini.local:8000/api/volume/current`; set with `curl -X POST reachy-mini.local:8000/api/volume/set -H 'Content-Type: application/json' -d '{"volume":100}'`. Then run the robot's built-in test: `curl -X POST reachy-mini.local:8000/api/volume/test-sound`. |
| `dev reachy` says unreachable           | Is the robot on and on the same network? `ping reachy-mini.local`. Is the service up? `ssh pollen@reachy-mini.local systemctl --user status reachy-bridge`.                                                                                                                       |
| 401 from the bridge                     | `REACHY_BRIDGE_TOKEN` differs between `.env` and the robot's `~/terrarium-reachy/.env`.                                                                                                                                                                                           |
| "Cloud voice failed; using local voice" | Gemini/OpenAI quota, credit, or timeout. The message was still spoken locally.                                                                                                                                                                                                    |
| Logs                                    | `ssh pollen@reachy-mini.local 'systemctl --user status reachy-bridge -n 50'` (the journal is not persistent, so `journalctl` shows nothing).                                                                                                                                      |

## API (bridge)

All endpoints require `Authorization: Bearer <token>`.

| Endpoint      | Body                                  | Notes                                          |
| ------------- | ------------------------------------- | ---------------------------------------------- |
| `POST /say`   | `{text, persona?, emotion?}`          | Synthesized on the robot with Piper            |
| `POST /play`  | `{audio_b64, sample_rate?, emotion?}` | 16-bit mono PCM, base64; used for cloud voices |
| `POST /emote` | `{emotion}`                           |                                                |
| `GET /health` |                                       | `{robot_connected, dry_run, queued}`           |

Requests are queued (up to 20) and played one at a time.

## Not built yet

The robot cannot hear. There is no wake word, microphone listening, or always-on observer mode; Reachy
only speaks when Terrarium sends him something.
