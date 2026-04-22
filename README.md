# Vitas

Grid-based, turn-based multi-agent fantasy sim. Third project in the
designer's series after Food Chain and Econ Sim. Design spec:
`/Users/danielhorsley/Desktop/fantasy_adventurer_SPEC.md`.

## Sprint 1 status

Headless sim only — no renderer, no adventurers, no player yet. Two
monster types (Skitterer, Hunter) plus a regrowing plant resource.
Stable oscillation validated across seeds 0–9 for 3000 ticks.

## Run

```bash
# Run 2000 ticks, write CSV:
python3 -m scripts.tune --seed 0 --ticks 2000 --out run.csv

# Stdout + sample every 100 ticks:
python3 -m scripts.tune --seed 0 --ticks 2000 --every 100

# Tests:
python3 -m pytest tests/ -v
```

## Layout

```
vitas/sim/config.py    MonsterDef, SimConfig, roster
vitas/sim/world.py     World, Monster, resolve_combat
scripts/tune.py        CLI + CSV runner
tests/test_world.py    determinism, invariants, combat math
```

## Next

Sprint 2: add NPC adventurers as the top-level mortality sink. The
three-level food web (plants → skitterers → hunters) oscillates stably
already; adventurers hunting hunters and bosses should slot in above.
