"""Minimal pygame observer for Vitas.

Observer only — no play mode, no scripted-player hooks. Exists so emergent
dynamics (NPC stat divergence, boss hunts, mid-tier extinction waves) are
legible without reading CSVs. Port + trim of foodchain's pygame_view.py.

Controls:
    SPACE  pause / resume
    N / .  single-step one tick (even while running)
    + / -  speed up / slow down
    R      reseed with a new random seed
    Q/ESC  quit
"""
from __future__ import annotations

import random
from typing import Optional

import pygame

from vitas.sim import SimConfig, World
from vitas.sim.world import Adventurer

# ------------------------------------------------------------------ layout
CELL = 12
MARGIN = 8
SIDEBAR_W = 240
STATUS_H = 84

# ------------------------------------------------------------------ colours
BG = (12, 12, 16)
GRID_EMPTY = (28, 28, 34)
PLANT = (38, 60, 42)
TEXT = (215, 215, 225)
DIM_TEXT = (120, 120, 135)
ADV_RING = (245, 245, 245)
HEADER = (230, 210, 130)
PANEL_BG = (20, 20, 28)
PANEL_BORDER = (55, 55, 65)


def _font(size: int, bold: bool = False) -> pygame.font.Font:
    try:
        f = pygame.font.SysFont("menlo,monospace,courier", size, bold=bold)
        if f is not None:
            return f
    except Exception:
        pass
    return pygame.font.Font(None, size)


class App:
    def __init__(self, cfg: SimConfig, initial_speed: int = 10):
        self.cfg = cfg
        self.world = World(cfg)

        grid_w = cfg.width * CELL
        grid_h = cfg.height * CELL
        win_w = MARGIN * 3 + grid_w + SIDEBAR_W
        win_h = MARGIN * 3 + grid_h + STATUS_H

        pygame.init()
        self.screen = pygame.display.set_mode((win_w, win_h))
        pygame.display.set_caption(f"Vitas — seed {cfg.seed}")
        self.clock = pygame.time.Clock()

        self.grid_rect = pygame.Rect(MARGIN, MARGIN, grid_w, grid_h)
        self.status_rect = pygame.Rect(
            MARGIN, MARGIN * 2 + grid_h, win_w - MARGIN * 2, STATUS_H
        )
        self.sidebar_rect = pygame.Rect(
            MARGIN * 2 + grid_w, MARGIN, SIDEBAR_W, grid_h
        )

        self.font_sm = _font(12)
        self.font_md = _font(14)
        self.font_lg = _font(16, bold=True)

        self.speed = max(1, initial_speed)   # ticks per second
        self.paused = False
        self._tick_acc = 0.0
        self.running = True

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        last = pygame.time.get_ticks()
        while self.running:
            now = pygame.time.get_ticks()
            dt_ms = now - last
            last = now

            self._handle_input()
            if not self.paused:
                self._tick_acc += dt_ms * self.speed / 1000.0
                # Cap per-frame ticks so a laggy frame doesn't fast-forward
                # thousands of ticks and freeze the UI.
                budget = 200
                while self._tick_acc >= 1.0 and budget > 0:
                    self.world.step()
                    self._tick_acc -= 1.0
                    budget -= 1
                if budget == 0:
                    self._tick_acc = 0

            self._draw()
            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()

    def _handle_input(self) -> None:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_q, pygame.K_ESCAPE):
                    self.running = False
                elif ev.key == pygame.K_SPACE:
                    self.paused = not self.paused
                elif ev.key in (pygame.K_n, pygame.K_PERIOD):
                    self.world.step()
                    self._tick_acc = 0
                elif ev.key in (pygame.K_EQUALS, pygame.K_PLUS):
                    self.speed = min(200, self.speed + 5)
                elif ev.key == pygame.K_MINUS:
                    self.speed = max(1, self.speed - 5)
                elif ev.key == pygame.K_r:
                    self._reseed()

    def _reseed(self) -> None:
        new_seed = random.randint(0, 10**6)
        self.cfg.seed = new_seed
        self.world = World(self.cfg)
        pygame.display.set_caption(f"Vitas — seed {new_seed}")

    # ------------------------------------------------------------------ draw
    def _draw(self) -> None:
        self.screen.fill(BG)
        self._draw_grid()
        self._draw_status()
        self._draw_sidebar()

    def _draw_grid(self) -> None:
        pygame.draw.rect(self.screen, GRID_EMPTY, self.grid_rect)
        w = self.world
        gx, gy = self.grid_rect.x, self.grid_rect.y

        # Plants — tinted background
        for (x, y) in w.plants:
            pygame.draw.rect(
                self.screen, PLANT,
                (gx + x * CELL, gy + y * CELL, CELL, CELL),
            )

        # Monsters — inset square in species colour
        for m in w.monsters:
            color = w.defs[m.species].color
            pygame.draw.rect(
                self.screen, color,
                (gx + m.x * CELL + 1, gy + m.y * CELL + 1, CELL - 2, CELL - 2),
            )

        # Adventurers — full cell with a white ring around a coloured core
        for a in w.adventurers:
            adef = w.defs[a.species]
            base = (gx + a.x * CELL, gy + a.y * CELL, CELL, CELL)
            inner = (gx + a.x * CELL + 2, gy + a.y * CELL + 2, CELL - 4, CELL - 4)
            pygame.draw.rect(self.screen, ADV_RING, base)
            pygame.draw.rect(self.screen, adef.color, inner)

    def _draw_status(self) -> None:
        s = self.status_rect
        pygame.draw.rect(self.screen, PANEL_BG, s)
        pygame.draw.rect(self.screen, PANEL_BORDER, s, 1)

        c = self.world.counts()
        a = self.world.adventurer_stats()
        tag = "  [PAUSED]" if self.paused else ""
        line1 = f"tick {self.world.tick:>6}    speed {self.speed:>3}/s{tag}"

        # Show all non-zero species counts in column order.
        parts = []
        for name in c:
            if c[name] > 0:
                parts.append(f"{name}:{c[name]}")
        line2 = "   ".join(parts) if parts else "(all extinct)"

        line3 = (
            f"adventurers {a['count']}   "
            f"avg lvl {a['avg_level']:.1f}   "
            f"max lvl {a['max_level']}   "
            f"total kills {a['total_kills']}"
        )
        hint = "SPACE pause   . step   +/- speed   R reseed   Q quit"

        self._blit(line1, s.x + 8, s.y + 6, self.font_md, HEADER)
        self._blit(line2, s.x + 8, s.y + 26, self.font_sm, TEXT)
        self._blit(line3, s.x + 8, s.y + 44, self.font_sm, TEXT)
        self._blit(hint, s.x + 8, s.y + 64, self.font_sm, DIM_TEXT)

    def _draw_sidebar(self) -> None:
        s = self.sidebar_rect
        pygame.draw.rect(self.screen, PANEL_BG, s)
        pygame.draw.rect(self.screen, PANEL_BORDER, s, 1)

        y = s.y + 6
        self._blit("ADVENTURERS", s.x + 8, y, self.font_md, HEADER)
        y += 22

        advs = sorted(self.world.adventurers, key=lambda a: -a.level)
        shown = advs[:12]
        if not advs:
            self._blit("(none alive)", s.x + 8, y, self.font_sm, DIM_TEXT)
            return

        for a in shown:
            if y > s.bottom - 44:
                break
            self._draw_adv_entry(a, s.x + 8, y, s.width - 16)
            y += 44

        if len(advs) > len(shown):
            self._blit(
                f"... +{len(advs) - len(shown)} more",
                s.x + 8, y, self.font_sm, DIM_TEXT,
            )

    def _draw_adv_entry(self, a: Adventurer, x: int, y: int, width: int) -> None:
        adef = self.world.defs[a.species]
        atk = adef.attack + a.attack_bonus
        dfn = adef.defence + a.defence_bonus
        max_hp = adef.max_hp + a.max_hp_bonus
        max_stam = adef.max_stamina + a.max_stamina_bonus
        name = {"mercenary": "Merc", "questing_knight": "Knight"}.get(
            a.species, a.species[:6].title()
        )

        # Colour swatch
        pygame.draw.rect(self.screen, adef.color, (x, y + 2, 8, 12))

        header = f"{name} L{a.level}  HP {a.hp}/{max_hp}"
        stats = f"  atk {atk}  def {dfn}  stam {a.stamina}/{max_stam}"

        # Kill breakdown — only show non-zero species, in roster order.
        kill_parts = []
        for prey in ("skitterer", "hunter", "lurker", "boss"):
            n = a.kills.get(prey, 0)
            if n:
                kill_parts.append(f"{prey[:2]}{n}")
        kills = "  " + " ".join(kill_parts) if kill_parts else ""

        self._blit(header, x + 12, y, self.font_sm, TEXT)
        self._blit(stats, x, y + 14, self.font_sm, DIM_TEXT)
        if kills:
            self._blit(kills, x, y + 28, self.font_sm, DIM_TEXT)

    def _blit(self, text: str, x: int, y: int, font, color) -> None:
        surf = font.render(text, True, color)
        self.screen.blit(surf, (x, y))
