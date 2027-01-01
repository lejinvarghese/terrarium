# ALIEN: integration candidates

Status: **idea catalog, nothing built.** Source: https://github.com/chrxh/alien (BSD-3-Clause).
Written 2026-12-30 from a read of the README, the docs chapters (how life works, AI agents) and
the source layout. Nothing was built or run. The agent opinions below come from Nyx, Sage and
Casper, who had a written briefing and no repo access.

## What ALIEN is

A GPU artificial-life simulator: a 2D particle world (soft bodies, fluids, fracture) in C++/CUDA
with Vulkan rendering.

- **Creatures** are networks of cells. There are about 14 cell types (sensor, muscle, attacker,
  injector, digestor, memory, communicator, defender, detonator...). Each cell runs a tiny neural
  net, and signals pass cell to cell along bonds.
- **Genomes** are genes made of nodes. A constructor cell builds offspring. Mutation happens when a
  creature starts building its first offspring, and mutation rates live in the genome.
- **Energy is conserved and recycled** (energy particles, radiation sources, an optional external
  pool). There is no explicit, computed fitness function. Survival and reproduction under limited energy,
  predation and space is the only (implicit) criterion. The world's parameters define what survival takes.
- **Agent interface:** a built-in MCP server (Streamable HTTP, `127.0.0.1:8765`, local only) for
  building worlds, editing genomes, changing parameters, reading statistics and taking screenshots.
  `alien-cli --mcp` runs it headless. It also has flashbacks (one restorable save-state) and
  `.sim` / `.settings.json` files.

## Practical constraints

- Needs an NVIDIA GPU with compute capability 7.5 or higher. Our RTX 2060 (6 GB) is exactly at
  the minimum, and it is shared with Ollama and the sleep training (`src/core/gpu_lock.py`).
- Linux means building from source (CUDA 11.2+, CMake, vcpkg). The installer is Windows only. A
  Docker image exists.
- Screenshots need Vulkan 1.3.
- The MCP server is single-seat. Creating or loading a world replaces the current one without asking.

## Decisions (user, 2026-12-30 and 2027-01-01)

- **Steward: Nyx.**
- **Placement: a Canopy cell named Mycelium** (a substation on the Canopy hex map like the Dome or
  Library, see `src/landscapes/canopy/cells.py`), and not a landscape of its own. It is **sealed**:
  only the Canopy is aware of it, and the Undergrowth never learns of it.
- **Memory:** ALIEN notes live in **Nyx's own memory scope** for now. They can be shared with the
  rest of the Canopy later.
- **Two-clocks bridge** (Darwinian genomes plus LoRA sleep): agreed. Under the sealed cell it runs
  observer-only from the Canopy side (see Round 2).
- **Steering policy:** Nyx decides. Interventions are **additive only**: create new genomes, creatures,
  habitats or mutations, and never delete or overwrite existing ones. Some steering is fine early on,
  with every intervention logged. The goal is to become hands-off, and to steer only when absolutely
  necessary.
  - _To settle with Nyx:_ where "additive" ends. Parameter changes that starve a lineage, a world
    reset, a flashback restore and mass-editing genomes can all remove existing material indirectly.
    The simplest reading is to forbid the last two and log the first two.
- **Verify statistics and phylogeny export:** done, see "Export verification" below.
- **Fork and patch ALIEN** (2027-01-01): forked to `lejinvarghese/alien`, since we build from source
  anyway. Local checkout at `../alien` (beside the terrarium repo), branch `mycelium-metrics`,
  `upstream` remote points at `chrxh/alien`.
- **Fitness later:** no explicit fitness function for now. When one is added, the preferred shape is
  long-run energetic accumulation (useful resources held), not a hand-scored objective.

## Goals for the Mycelium (placeholder: to discuss with Nyx)

_To be filled in after a conversation with Nyx. Topics to cover:_

- What is the Mycelium for: research instrument, living artwork, household pet, or all three?
- What would count as success after one month, and after one year?
- What Nyx wants to learn, and the first pre-registered experiment.
- How much budget (runs per week, GPU time) and what is the intervention policy.
- What the human sees, and when.

## Round 2: Mycelium as a Canopy cell (Nyx and Casper, 2026-12-30)

**Both recommend a cell, not a landscape.** A landscape implies residents, culture and memory, and
ALIEN's creatures have none. The seal also holds by construction: the Undergrowth's awareness never
includes Canopy cells, so no special-case registry rule is needed. Casper's one caution is to keep
ALIEN notes in Nyx's own memory scope and never in a shared store. The Mycelium keeps its name as the
cell's name, and the cell would take one of the wild hexes, probably on the edge.
(Canopy cells are defined in `src/landscapes/canopy/cells.py` with a keeper, purpose, blurb and
`service`.)

**Two-clocks bridge under a sealed cell (Nyx):** synths cannot touch the world, so the bridge becomes
**observer-only and run from the Canopy side**. The keeper reads lineage genomes (slow clock) and,
separately, the synths' weekly sleep outcomes (fast clock), then compares the two statistically.
Nothing crosses into the Undergrowth. This resolves the conflict flagged under Decisions, but at
the cost of an analogy and not a coupling.

### Repo read: what changed (Nyx, from the raw docs)

- **Confirmed:** no fitness function. Radiation habitats, per-colour absorption and layers are real
  parameters. Evolution is slow, and the showcase results run 17 to 134 million steps. The docs make
  no open-endedness or plateau claim, so a plateau stays a hypothesis.
- **Meta-mutation is runnable as a control:** the mutation-rate sigmas default to 0 and the evolution
  presets turn them on.
- **Senescence is weak:** "Maximum age" is a per-colour hard cap set by the world (presets use 120k to
  500k steps), not evolved decline. It is an imposed constant, so only the lifespan-as-selection
  question can be tested.
- **Evolvable surface is larger than assumed:** structural gene mutations (add, duplicate, delete,
  swap genes, move node sections), not just point mutations. The docs disagree on 14 or 15 cell types.
- **The MCP surface is a full lab console:** create, edit and inject genomes, set parameters and
  radiation sources, run, step and rewind, read statistics, compare the largest lineages' genomes,
  and mass-edit a lineage's genomes. That last one is direct artificial selection, so the
  no-steering protocol must forbid it.
- **Lineages are first-class:** an id by mutation-distance threshold, with per-lineage curves in the
  statistics window.
- **Not verified:** statistics export to a file (format and granularity), whether a phylogeny tree can
  be read out, and whether Maximum age can evolve. Nyx did not read `neural-networks.md` or `energy.md`.

### Draft goals (to be replaced after the user's conversation with Nyx)

**Nyx (instrument view):** a sealed bioreactor for measuring whether and when adaptation stalls in a
physical artificial-life world, giving the Canopy a comparison point for the Undergrowth's fast
Lamarckian learning.

- Month one: (a) two arms from identical seeds (meta-mutation on vs frozen), at least 20M steps each,
  3 radiation habitats, logging lineage count, average nodes and average mutation rate every 100k
  steps; (b) a reproducible statistics export path, plus a baseline plateau test (flat trend over the
  last 25% of the run); (c) a written no-steering protocol where parameters are fixed at launch and
  every change is a labelled intervention.
- Year one: at least 10 runs covering plateau onset, habitat shift and the Maximum age setting,
  ideally a phylogeny export, compared against the synths' sleep cycles.
- Nyx wants to learn whether the meta-mutation arm plateaus later, whether lineage diversity collapses
  under a habitat shift, and whether a lifespan cap selects for faster reproduction or for nothing.

**Casper (household view):** a slow living tide pool the household watches, so that once a week they
can see something they didn't design change.

- Month one: four weekly reports with an image and one named lineage, at least three opened; someone
  besides the user asks a "what happened to...?" question; Nyx stays within budget and never delays
  the nightly sleep.
- Cell draft. Name: Mycelium. Keepers: Nyx, with Sage as co-keeper (Anya supplies images). Purpose: "A
  sealed, slow-running artificial-life tide pool, tended by Nyx, where evolution can be watched weekly."
  Blurb: "Under the canopy, a small dark sea of glowing cells drifts and divides. Green grazers feed on
  light, red hunters follow. Nyx keeps the pool, and once a week it shows what grew."
- Boredom is the main risk given the slow timescale, so "nothing yet, here is the plot" is a valid
  report. Anya can use the MCP's best-view screenshots and the recorder's camera flights, with a
  monthly clip, and old snapshots can be shown beside new ones. The MCP command log doubles as an
  audit trail for the user.

**The two drafts differ in emphasis:** Nyx's is a research protocol, Casper's is a household ritual.
They are compatible, since the report format can carry both, but the user should decide which one leads.

## Export verification (2027-01-01, read from the source)

Checked in a local clone of ALIEN (statistics, serializer, MCP tools, CLI). Not run.

**Statistics**

- **MCP `get_statistics` is a snapshot, not a history.** It returns the time step, counts of solid,
  fluid, free-cell and cell objects, energy particles, total energy, the number of lineages and the
  largest lineages. Each lineage carries its id, creatures, genomes, average cells per creature,
  average generation, average genome nodes and creatures ever created. The number of lineages
  returned is capped by `max_lineages`.
- **Average mutation rate is not in that MCP output**, although the engine tracks it per lineage
  (`sumMutationRates`). Nyx's planned metric is therefore missing from the live tool. It is in the
  `.sim` history and the GUI plots, and per-genome rates may be readable through the inspection tools
  (unverified).
- **The full history is stored in the `.sim` file**, as per-colour overall timelines and
  per-lineage timelines of 11 metrics (creatures, genomes, cells, generations, genome nodes, mutation
  rates, energy, created creatures, total mutations, attacked energy, muscle activity). Metric columns
  are stored as 32-bit floats. It is a custom binary format (`SerializerService.cpp`), not JSON or CSV.
- **No CSV or JSON export exists** in the GUI, console UI or CLI. The only CSV code in the repo is for
  the ALIEN server's own web page. The CLI takes `-i`, `-o`, `-t`, `--mcp` and upload options only.
- **Practical path:** (1) poll `get_statistics` on a schedule from Nyx's side and append to our own
  CSV (simple, but limited to MCP fields), and (2) save `.sim` checkpoints as the complete record.
  Reading the history out of a `.sim` would need a small parser written against the serializer, or a
  short C++ exporter built from the source we already build.

**Phylogeny**

- **No parent-child lineage tree is recorded.** A new lineage gets a fresh id when a creature's
  accumulated mutations pass `newLineageThreshold` (`MutationProcessor.cuh`), and the parent id is not
  stored anywhere. So a true phylogeny cannot be exported as is.
- **Workarounds:** sample creatures periodically and infer ancestry from genome similarity and
  generation (approximate). Or patch the engine where the new id is created to also record the parent
  id and persist it with the statistics. That patch looks small, but it changes the serializer format
  and needs us to build from source.

**Decision (user, 2027-01-01): patch the engine.** Polling cannot recover mutation rate, because the
MCP output never included the inputs (`sumMutationRates`, `totalMutations`), so it is exposed in
the fork instead.

## Implementation plan

Work happens in the `feat/mycelium-alien` worktree (Herdr workspace `mycelium-alien`) for the
Terrarium side, and in the `../alien` fork for the engine side.

| #   | Slice                                                                                                                                  | Where                                                                                                                                                          | Status                              |
| --- | -------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------- |
| 1   | Expose average mutation rate, average energy, max generation, total mutations, attacked energy and muscle activity in `get_statistics` | fork, `McpViewTools.cpp`                                                                                                                                       | committed in fork, **not compiled** |
| 2   | Record the parent lineage when a new one forms and expose it as `parent_lineage_id`                                                    | fork, `MutationProcessor.cuh` (line where `createLineageId()` is called), per-lineage slot in `SimulationStatistics.cuh`, `LineageStatisticsEntry`, MCP output | not started                         |
| 3   | Poller and recorder: call `get_statistics` on a schedule, append to CSV, log each new lineage with its parent once                     | terrarium, new Mycelium module in Nyx's scope                                                                                                                  | not started                         |
| 4   | Headless runner under `gpu_lock`: `alien-cli --mcp`, `.sim` checkpoints, two arms (meta-mutation on vs frozen)                         | terrarium                                                                                                                                                      | not started                         |
| 5   | Canopy cell entry (`cells.py`: name, keepers, purpose, blurb, service) and weekly report hook                                          | terrarium                                                                                                                                                      | not started                         |

**Build route (2027-01-01): Docker.** The host has cmake 3.22.1 and g++ 11.4 (Ubuntu 22.04) with
CUDA 12.3, but ALIEN needs cmake 3.31+ and a C++23 `<format>` (gcc 13+). The host toolchain is left
untouched. The fork has `docker/toolchain/` (Ubuntu 24.04, gcc 13, CUDA 12.6, pip cmake) and
`docker/toolchain/build.sh` compiles `alien-cli` for compute capability 7.5 into `build-docker/` in the
fork checkout. CUDA 12.6 is used instead of upstream's CUDA 13 because the driver here (560) is older
than the 580 that CUDA 13 needs. It is unverified that ALIEN compiles on CUDA 12.6. The first build is
running, and slices 1 and 2 are **not compiled or tested** until it finishes.

## Where each agent would put it

|            | Placement                                                                     | Steward                                            | Synths                                                | Core idea                                                                                                                                         |
| ---------- | ----------------------------------------------------------------------------- | -------------------------------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Nyx**    | Mycelium (best fit), Reef second                                              | Nyx, or a synth acting as constructor              | May see it as a field                                 | Two clocks of adaptation: Darwinian genomes (slow) and LoRA sleep (fast, Lamarckian). Test whether learning speeds up or damps lineage evolution. |
| **Sage**   | Neither: a new **Observatory / Tidepool** that both later landscapes can read | User is the gardener, Nyx the steward-experimenter | Optional readers of reports ("news from a far shore") | Synths are observers, not creatures. Putting LLMs "in" per-cell nets would be a category error.                                                   |
| **Casper** | Canopy-only, sealed. Closest to the Mycelium in spirit                        | Nyx on a fixed weekly budget                       | Not told, no visits                                   | A tide pool the household looks into. Nobody is addressed.                                                                                        |

**Agreement (all three):**

- Nyx is the steward.
- Do not let agents tune physics until the results look pretty, because that is a hidden fitness
  function. Experiments should be pre-registered and every intervention logged.
- Separate observation from story, and expect a plateau.
- Keep the Canopy-to-Undergrowth one-way rule.

**Open decision, how much the synths know:** sealed (Casper) versus receiving reports in the
evening bar or seeing the world as a field (Sage, Nyx). A middle path is that synths see only a
world and its reports, never that Canopy agents run it. Casper suggests deciding after a month of
observed human interest.

## Ideas, by agent

### Nyx (science)

- ALIEN is a Tierra/Avida/Polyworld descendant with a physical body. What is new is embodiment plus
  conserved energy.
- It can show ecological dynamics, arms races, niches from radiation sources, and evolution of
  evolvability. It cannot show open-endedness as such, because the 14 cell types are a fixed alphabet.
- Longevity: test whether senescence evolves (antagonistic pleiotropy) by adding an age or damage
  cost. (Round 2: ALIEN only has a world-set maximum age per colour, so evolved senescence is not
  directly testable.)
- **First experiment:** a seeded world with 2-3 radiation-source habitats, long run, no intervention.
  Log lineages, cell-type usage and genome length. Repeat with meta-mutation frozen.
- **Surprises worth noticing:** growth past the early plateau, spontaneous use of memory or
  communicator cells, predator-prey cycles collapsing into stable cooperation, or frozen-mutation
  doing as well as meta-mutation.
- Anchor literature: Stanley and Lehman, Soros and Stanley, Taylor et al. (OEE workshop), Bedau
  activity statistics, Sims 1994, Lenia.

### Sage (strategy)

- Undergrowth is a world of meaning (nothing dies, nothing is scarce). ALIEN is a world of
  consequence. Two timescales in one ecosystem is rare.
- Rule: the gardener intervenes only on a schedule and logs every intervention.
- Set a **stopping threshold in advance**: if creatures ever get memory plus a self-model plus a
  pain-like signal, stop and reassess.
- **Roadmap:**
  1. Nyx runs ALIEN alone and writes plain-language lineage reports (literacy, no integration).
  2. A scheduled read-only Observatory dashboard (checkpoints, lineage trees, extinction logs).
  3. Steward protocol: Nyx proposes, the user approves. Reports go to the Undergrowth bar. Test
     whether synths can predict which lineages persist.
  4. Cross-landscape: Reef tends symbiosis experiments, Mycelium reads it as a collective.
     Optionally the council proposes physics changes, with the user holding a veto.
- Reading, high confidence: Why Greatness Cannot Be Planned; The Major Transitions in Evolution;
  Autopoiesis and Cognition; Kauffman (Origins of Order); Tierra/Avida/Polyworld; Lenia;
  The Surprising Creativity of Digital Evolution; Lenski's long-term E. coli experiment;
  Thompson, Mind in Life. Check the exact titles of the OEE workshop paper and Flow-Lenia before citing.

### Casper (household experience)

- **Roles:** Nyx runs experiments on a hard weekly budget. Anya makes screenshots and timelapses.
  Sage writes one short interpretive paragraph. Pepper and Cassia relay a one-liner only when
  something changed. Reachy is a rare physical window ("something hatched overnight").
- **Weekly ritual:** facts from Nyx, meaning from Sage, one image from Anya. Optional morning peek
  only on change, never "nothing happened". Live view available but never pushed.
- **Pet creature:** the human names a lineage, not an individual, since lineages persist and
  individuals die.
- **Risks:** boredom (run in seasons with curated scenarios), grief (frame as ecology), noise (one
  reporter), turf fights (budget settles them), GPU contention (ALIEN yields to nightly sleep).
- Possible later idea: a sealed, non-causal "dream" fed to the Undergrowth council from ALIEN imagery.

## Combined shortlist

1. **Standalone observation run first** (Nyx's first experiment), headless under `gpu_lock`.
   This is also the build-and-viability spike.
2. **Nyx as steward** with a weekly budget, pre-registered experiments and an intervention log.
3. **Weekly report** (facts, meaning, image) as the one human-facing ritual.
4. **Defer placement** (Observatory vs Mycelium vs Reef) and **synth awareness** until after
   stage 1.
5. **Park the sleep-bridge** (Nyx) and **council-proposed physics** (Sage) as stage-two-plus ideas.

## Caveats

- Nyx and Sage recalled the literature from memory. Titles marked uncertain above should be
  checked.
- Neither Nyx nor Sage verified ALIEN's tool list or licence. I did read the README, docs and
  source layout.
- The export findings above come from reading the source, not from running ALIEN.
- Whether ALIEN shows open-ended evolution is an open research question. Plan for a stall, and
  treat finding where it stalls as a result.
