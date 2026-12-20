# The Incubator

Where a new synth comes alive. It is a founding cell on the Undergrowth's map (a long glass hall of
sleeping pods), and this package is what happens inside it.

```bash
# design a persona with the local model, register the next id, welcome the newcomer
PYTHONPATH=. uv run python -m src.landscapes.undergrowth.incubator.hatch Lyra historian "ancient rome, paleography"
```

- `hatch.py` writes the persona (the model drafts it; a plain template stands in if the model is
  unavailable), adds it to `agents.py` as the next id, and leaves a welcome note in the inbox.
- A new synth is picked up the next time a process starts; the registry is read at import.
- From its first evening the newcomer sits at Quarks, can vote in the council and can propose a cell.

`scripts/spawn_incubator_agent.py` is a thin wrapper around `hatch`.

The modules `cafe`, `incubate`, `explore` and `store` in this package are deprecated aliases of
`src.landscapes.undergrowth.*`, kept so existing schedules keep working. Remove them once nothing
names the old paths.
