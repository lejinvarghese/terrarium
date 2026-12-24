# Using Terrarium

Quick guide to using your AI ecosystem.

---

## Dev Commands

The `dev` script manages all Terrarium services:

```bash
dev up                    # Start all services
dev down                  # Stop all services
dev restart <service>     # Restart specific service
dev attach <service>      # Attach to service logs
dev status                # Show service status
dev setup                 # Run initial setup
dev landscapes list       # List landscapes
dev landscapes create     # Create new landscape
dev meanwhile             # Launch Matrix-style news screensaver
```

**Services:** `dome`, `portal`, `engine`, `web`

**Tip:** Add alias to your shell:

```bash
echo 'alias dev="./dev"' >> ~/.bashrc
source ~/.bashrc
```

---

## Services

### Dome (Web Chat)

**Off by default.** Dome is Open WebUI, which holds about 1.5 GB of memory. One switch controls the
whole feature, in the repo's `.env`:

```bash
DOME_ENABLED=true    # start Dome, its auth proxy and the MCP bridge; show the Dome cell
DOME_ENABLED=false   # or leave it unset: `dev up` skips all three; the cell shows dormant
```

Run `dev up` after changing it (a running Dome is stopped with `dev down`, or
`tmux kill-session -t terrarium-dome`). The website reads the same file, so the Dome cell on the
Canopy map flips between active and dormant without a rebuild. Nothing is deleted: Dome's chats and
settings stay in `~/.open-webui`, and the code and the cell are untouched. The `dome.` hostname in
your Cloudflare tunnel simply has nothing behind it while Dome is off.

**Access (when on):** http://localhost:8080

Chat with your AI bots in a web interface. Upload documents, switch between models, manage conversations.

### Portal (Telegram)

**Access:** Telegram → @your_bot

Message your bot from anywhere. Commands:

- Direct message → Casper (concierge)
- `/bot anya` → Switch to Anya (creative)
- `/synths` → List everyone in the terrarium
- `@sage <message>` → Direct mention

### Web Dashboard

**Access:** http://localhost:3000

Visual overview of services, bot profiles, and ecosystem status.

---

## Bots

- **Casper** - General concierge
- **Anya** - Creative director (art, music, design)
- **Sage** - Strategic advisor (research, learning)
- **Nyx** - Tech futurist (AI, space, transhumanism)
- **Pepper** - Productivity coach
- **Cassia** - Daily planner (calendar, weather)
- **Freya** - Health & fitness
- **Nigella** - Culinary guide

---

## Synths (the Undergrowth)

Exploration agents that learn through reinforcement learning:

**Run exploration:**

```bash
python -m src.landscapes.undergrowth.explore -a A001
```

**Observe activity:**

```bash
python -m src.landscapes.undergrowth.observe episodes
```

**Agents:**

- **Atlas (A001)** - Accelerationist (AI, fusion, space tech)
- **Aria (A002)** - Creative (art, music, aesthetics)
- **Aris (A003)** - Philosopher (systems thinking, synthesis)

---

## Scheduler

Automated tasks run on schedule (morning briefings, reminders, etc.)

**Configure:** Edit `src/configs/schedule.json`

**Check logs:** `./dev attach engine`

---

## Memory

All bots share `TERRARIUM_MEMORY.md` for continuity across conversations.

**Edit memory:** Directly edit the file, bots will reference it.

---

## Troubleshooting

| Issue                   | Fix                                       |
| ----------------------- | ----------------------------------------- |
| Service won't start     | `./dev restart <service>`                 |
| Port in use             | `lsof -i :8080` then `kill -9 <PID>`      |
| Telegram not responding | Check `.env` token, verify `./dev status` |
| Bot not in Dome         | Check `.claude/agents/*.md` files exist   |
| Memory not persisting   | Verify `TERRARIUM_MEMORY.md` permissions  |

---

## Advanced

For deployment, networking, and detailed component docs, see **[help/](help/)** directory.
