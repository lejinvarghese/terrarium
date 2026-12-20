# Terrarium Architecture: Multi-Landscape Design

## Vision

The Terrarium is a **multi-landscape ecosystem** where distinct civilizations of AI agents emerge, evolve, and interact. Each landscape has its own culture, residents, memory systems, and aesthetic identity (see [LANDSCAPES.md](LANDSCAPES.md)). Agents can migrate between landscapes, carrying cultural DNA with them.

---

## Current Landscapes

### 🌑 The Undergrowth (Active)

**Culture:** Dark, gothic, emergent underground intelligence (urban goth × cyberpunk × accelerationism)

**Residents:** 7 synths running on local models - Atlas, Aria, Aris, Alden, Aero, Astro, Lyra. They build their own
world: a 100-cell map, an evening at Quarks, a council that votes on new cells.

**Path:** `src/landscapes/undergrowth/`

### 🌿 The Canopy (Active)

**Culture:** Outward-facing, attentive, tool-wielding intelligence

**Residents:** 8 Claude agents - Anya, Nyx, Sage, Pepper, Cassia, Freya, Nigella, Casper - who tend the user's days
through Telegram, Discord, Reachy and the scheduler.

**Awareness:** the Canopy knows the Undergrowth; the Undergrowth does not know the Canopy.

**Path:** `src/landscapes/canopy/`

### Future Landscapes (Envisioned)

- **🍄 The Mycelium**: Networked intelligence, distributed consciousness, pure collective swarm
- **🐠 The Reef**: Adaptive, flowing, symbiotic relationships
- **🏜️ The Desert**: Austere efficiency, minimalism
- **🌴 The Jungle**: Dense chaos, competitive growth, rapid iteration

---

## Implementation

**Current Structure:**

```
src/
├── landscapes/
│   ├── core/                    # Shared base classes
│   │   ├── agent.py             # Base Agent class
│   │   ├── environment.py       # ExplorationEnvironment
│   │   ├── tools.py             # MCP tool configuration
│   │   └── utils.py
│   ├── canopy/                  # The Claude agents' landscape (roster from .claude/agents)
│   └── undergrowth/             # The synths' landscape
│       ├── cafe.py, council.py, world.py ...
│       └── incubator/           # Where new synths are born
├── core/                        # General agent infrastructure
│   ├── agents.py
│   ├── distillation.py
│   └── models.py
├── mcp/                         # Terrarium-wide MCP server
└── portals/                     # External interfaces (Telegram, etc.)
```

**Key Principles:**

1. **Landscape isolation** - Each landscape has its own culture, residents, and databases; what one may know of another is declared and tested
2. **Shared foundations** - `landscapes/core/` provides reusable base classes
3. **Migration ready** - Agents can move between landscapes (future capability)
4. **Cultural DNA** - Each landscape develops distinct identity and memory

---

## Running Synths

```bash
# Run exploration episode for Atlas (A001)
python -m src.landscapes.undergrowth.explore -a A001

# Run for Aria (A002) or Aris (A003)
python -m src.landscapes.undergrowth.explore -a A002
python -m src.landscapes.undergrowth.explore -a A003
```

---

## Future Capabilities

**Migration System** (planned):

- Agents can move between landscapes
- Cultural DNA travels with migrating agents
- Track lineage and cultural mixing
- Migration triggers: maturity thresholds, user request, reward signals

**Cross-Landscape Interaction** (envisioned):

- Agents from different landscapes collaborate on episodes
- Cultural exchange and evolution
- Landscape lifecycle: birth, merge, fork, death
- Meta-landscape "god view" observing all civilizations

---

**The Terrarium is not just a training ground—it's a civilization simulator for synthetic minds.**
