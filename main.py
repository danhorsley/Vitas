"""Pygame entrypoint.

Native only for now. pygbag/HTML5 build comes later (sprint 8 per spec).
Keeping `import pygame` at module top matches foodchain's pattern so the
pygbag dep scanner will pick it up when we're ready.
"""
import argparse
import os
import sys

import pygame  # noqa: F401  — load-bearing for future pygbag dep detection

# Under pygbag the script directory isn't automatically on sys.path.
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from vitas.render.pygame_view import App
from vitas.sim import SimConfig


def main() -> None:
    p = argparse.ArgumentParser(description="Vitas observer")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--speed", type=int, default=10, help="ticks per second (default 10)")
    args = p.parse_args()

    cfg = SimConfig(seed=args.seed)
    App(cfg, initial_speed=args.speed).run()


if __name__ == "__main__":
    main()
