"""Headless runner for parameter tuning.

Run a sim for N ticks and print/write population counts per tick. CSV out
so you can plot with whatever you like. World-level scalar params are
exposed as CLI flags. For monster-level sweeps, write a short script that
constructs a SimConfig with a custom roster and calls run_sim().

Usage:
    python -m scripts.tune
    python -m scripts.tune --ticks 5000 --out run.csv
    python -m scripts.tune --seed 42
"""
from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import fields
from pathlib import Path
from typing import Iterable, TextIO

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vitas.sim import SimConfig, World
from vitas.sim.config import SPRINT1_MONSTERS, SPRINT3_MONSTERS

ROSTERS = {"sprint1": SPRINT1_MONSTERS, "sprint3": SPRINT3_MONSTERS}
_SCALAR_TYPES = (int, float, str, bool)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Vitas headless sim runner")
    p.add_argument("--ticks", type=int, default=2000)
    p.add_argument("--out", type=str, default=None, help="CSV path; stdout if omitted")
    p.add_argument("--every", type=int, default=1, help="sample every N ticks")
    p.add_argument("--roster", choices=ROSTERS, default="sprint3")
    for f in fields(SimConfig):
        if not isinstance(f.default, _SCALAR_TYPES):
            continue
        flag = "--" + f.name.replace("_", "-")
        p.add_argument(flag, type=type(f.default), default=None)
    return p


def cfg_from_args(args: argparse.Namespace) -> SimConfig:
    cfg = SimConfig(monsters=list(ROSTERS[args.roster]))
    for f in fields(SimConfig):
        if not isinstance(f.default, _SCALAR_TYPES):
            continue
        v = getattr(args, f.name)
        if v is not None:
            setattr(cfg, f.name, v)
    return cfg


def run_sim(cfg: SimConfig, ticks: int, every: int, out: TextIO) -> None:
    world = World(cfg)
    mnames = [m.name for m in cfg.monsters]
    anames = [a.name for a in cfg.adventurers]
    writer = csv.writer(out)
    writer.writerow(
        ["tick", "plant"] + mnames + anames + ["adv_avg_level", "adv_max_level", "adv_total_kills"]
    )

    def row(t: int) -> Iterable[object]:
        c = world.counts()
        a = world.adventurer_stats()
        return (
            [t, c["plant"]]
            + [c[n] for n in mnames]
            + [c[n] for n in anames]
            + [round(a["avg_level"], 2), a["max_level"], a["total_kills"]]
        )

    writer.writerow(row(0))
    for t in range(1, ticks + 1):
        world.step()
        if t % every == 0 or t == ticks:
            writer.writerow(row(t))
            if all(world.counts()[n] == 0 for n in mnames + anames):
                print(f"# all agents extinct at tick {t}", file=sys.stderr)
                break


def main() -> int:
    args = build_parser().parse_args()
    cfg = cfg_from_args(args)
    out_f = open(args.out, "w", newline="") if args.out else sys.stdout
    try:
        run_sim(cfg, args.ticks, args.every, out_f)
    finally:
        if out_f is not sys.stdout:
            out_f.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
