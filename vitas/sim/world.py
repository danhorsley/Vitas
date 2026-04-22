"""Headless simulation core. No pygame, no I/O — just rules.

Notes:
  * One tick = one call to World.step(). Deterministic given config.seed.
  * Toroidal wrap while tuning basic equilibria.
  * Combat is resolved fully within the tick it begins: simultaneous-damage
    autobattle folded into one resolution via the `resolve_combat` helper.
    Hunter attacks adjacent Skitterer -> fight plays out analytically, winner
    moves onto the loser's cell, loser is reaped end-of-tick.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from math import ceil
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

from vitas.sim.config import AdventurerDef, MonsterDef, SimConfig

Cell = Tuple[int, int]


@dataclass
class Monster:
    species: str
    x: int
    y: int
    hp: int
    stamina: int
    age: int = 0                         # lifetime ticks; max_age caps this
    age_at_last_breed: int = 0           # first breed fires at age >= breed_age
    idle_ticks: int = 0                  # consecutive non-fight ticks; drives stamina regen

    @property
    def pos(self) -> Cell:
        return (self.x, self.y)


@dataclass
class Adventurer:
    species: str
    x: int
    y: int
    hp: int
    stamina: int
    age: int = 0
    idle_ticks: int = 0
    # Stat bonuses accumulated per kill (per MonsterDef.kill_stat_reward).
    attack_bonus: int = 0
    defence_bonus: int = 0
    max_hp_bonus: int = 0
    max_stamina_bonus: int = 0
    kills: Dict[str, int] = field(default_factory=dict)

    @property
    def pos(self) -> Cell:
        return (self.x, self.y)

    @property
    def total_kills(self) -> int:
        return sum(self.kills.values())

    @property
    def level(self) -> int:
        return 1 + self.total_kills


@dataclass
class CombatOutcome:
    winner: Optional[Monster]   # None on a tie (both die)
    winner_hp_loss: int         # damage taken by winner; 0 on tie


def _effective_atk_def(actor, defs) -> Tuple[int, int]:
    """Base stats from the def, plus any bonuses accumulated on the actor
    (Adventurer stat growth). Monsters have no bonuses so always return
    base values."""
    d = defs[actor.species]
    atk = d.attack + getattr(actor, "attack_bonus", 0)
    dfn = d.defence + getattr(actor, "defence_bonus", 0)
    return atk, dfn


def resolve_combat(a, b, defs) -> CombatOutcome:
    """Simultaneous-damage fight between A and B, run to death analytically.

    Each "combat tick": A deals max(1, atk_A - def_B) to B, B deals max(1,
    atk_B - def_A) to A. First to 0 HP loses. Ties (both die same tick) are
    reported as winner=None. Actors may be Monsters or Adventurers; stat
    bonuses on Adventurers are applied via `_effective_atk_def`."""
    atk_a, def_a = _effective_atk_def(a, defs)
    atk_b, def_b = _effective_atk_def(b, defs)
    dmg_ab = max(1, atk_a - def_b)
    dmg_ba = max(1, atk_b - def_a)
    ticks_a_wins = ceil(b.hp / dmg_ab)
    ticks_b_wins = ceil(a.hp / dmg_ba)
    if ticks_a_wins < ticks_b_wins:
        return CombatOutcome(winner=a, winner_hp_loss=ticks_a_wins * dmg_ba)
    if ticks_b_wins < ticks_a_wins:
        return CombatOutcome(winner=b, winner_hp_loss=ticks_b_wins * dmg_ab)
    return CombatOutcome(winner=None, winner_hp_loss=0)


class World:
    def __init__(self, config: SimConfig):
        self.cfg = config
        self.rng = random.Random(config.seed)
        self.tick: int = 0

        self.defs: Dict[str, object] = {m.name: m for m in config.monsters}
        for adef in config.adventurers:
            if adef.name in self.defs:
                raise ValueError(f"duplicate name in roster: {adef.name!r}")
            self.defs[adef.name] = adef
        if len(self.defs) != len(config.monsters) + len(config.adventurers):
            raise ValueError("duplicate names in SimConfig rosters")
        for mdef in config.monsters:
            missing = mdef.eats - set(self.defs)
            if missing:
                raise ValueError(
                    f"monster {mdef.name!r} eats unknown species: {sorted(missing)}"
                )
        for adef in config.adventurers:
            missing = adef.eats - set(self.defs)
            if missing:
                raise ValueError(
                    f"adventurer {adef.name!r} eats unknown species: {sorted(missing)}"
                )

        self.monsters: List[Monster] = []
        self.adventurers: List[Adventurer] = []
        self.occupied: Dict[Cell, object] = {}   # Monster | Adventurer
        self.plants: Set[Cell] = set()
        self._populate()

    # ------------------------------------------------------------------ setup

    def _populate(self) -> None:
        cfg = self.cfg
        cells = [(x, y) for x in range(cfg.width) for y in range(cfg.height)]
        self.rng.shuffle(cells)

        n_plants = int(cfg.plant_initial_density * len(cells))
        self.plants = set(cells[:n_plants])

        idx = 0
        for mdef in cfg.monsters:
            placed = 0
            while placed < mdef.initial_count and idx < len(cells):
                cell = cells[idx]
                idx += 1
                if cell in self.occupied:
                    continue
                m = Monster(
                    species=mdef.name,
                    x=cell[0],
                    y=cell[1],
                    hp=mdef.max_hp,
                    stamina=mdef.max_stamina,
                )
                self.monsters.append(m)
                self.occupied[cell] = m
                placed += 1

        for adef in cfg.adventurers:
            placed = 0
            while placed < adef.initial_count and idx < len(cells):
                cell = cells[idx]
                idx += 1
                if cell in self.occupied:
                    continue
                a = Adventurer(
                    species=adef.name,
                    x=cell[0],
                    y=cell[1],
                    hp=adef.max_hp,
                    stamina=adef.max_stamina,
                )
                self.adventurers.append(a)
                self.occupied[cell] = a
                placed += 1

    # ----------------------------------------------------------------- helpers

    def _wrap(self, x: int, y: int) -> Cell:
        return (x % self.cfg.width, y % self.cfg.height)

    def _neighbours(self, x: int, y: int) -> List[Cell]:
        return [
            self._wrap(x + 1, y),
            self._wrap(x - 1, y),
            self._wrap(x, y + 1),
            self._wrap(x, y - 1),
        ]

    def _wrap_delta(self, a: int, b: int, size: int) -> int:
        d = (b - a) % size
        if d > size // 2:
            d -= size
        return d

    def _nearest_in_vision(
        self,
        actor,
        targets: FrozenSet[str],
        vision: int,
        predicate=None,
    ) -> Optional[Cell]:
        best_pos: Optional[Cell] = None
        best_dist = vision + 1
        ax, ay = actor.x, actor.y
        for dx in range(-vision, vision + 1):
            for dy in range(-vision, vision + 1):
                if dx == 0 and dy == 0:
                    continue
                d = max(abs(dx), abs(dy))
                if d >= best_dist:
                    continue
                cell = self._wrap(ax + dx, ay + dy)
                occ = self.occupied.get(cell)
                if occ is None or occ.hp <= 0:
                    continue
                if occ.species not in targets:
                    continue
                if predicate is not None and not predicate(occ):
                    continue
                best_dist = d
                best_pos = cell
        return best_pos

    def _directional_step(
        self, from_pos: Cell, to_pos: Cell, away: bool
    ) -> Optional[Cell]:
        w, h = self.cfg.width, self.cfg.height
        dx = self._wrap_delta(from_pos[0], to_pos[0], w)
        dy = self._wrap_delta(from_pos[1], to_pos[1], h)
        if away:
            dx, dy = -dx, -dy
        sx = (dx > 0) - (dx < 0)
        sy = (dy > 0) - (dy < 0)
        tries: List[Cell] = []
        if abs(dx) >= abs(dy):
            if sx:
                tries.append(self._wrap(from_pos[0] + sx, from_pos[1]))
            if sy:
                tries.append(self._wrap(from_pos[0], from_pos[1] + sy))
        else:
            if sy:
                tries.append(self._wrap(from_pos[0], from_pos[1] + sy))
            if sx:
                tries.append(self._wrap(from_pos[0] + sx, from_pos[1]))
        for c in tries:
            if c not in self.occupied:
                return c
        return None

    # -------------------------------------------------------------------- tick

    def step(self) -> None:
        self._regrow_plants()
        # Combined randomised action order — monsters and adventurers act on
        # the same turn sequence so ordering effects wash out across seeds.
        actors: List[object] = list(self.monsters) + list(self.adventurers)
        self.rng.shuffle(actors)
        for actor in actors:
            if actor.hp <= 0:
                continue
            if isinstance(actor, Adventurer):
                self._step_adventurer(actor)
            else:
                self._step_monster(actor)
        self._reap()
        self.tick += 1

    def _regrow_plants(self) -> None:
        p = self.cfg.plant_regrow_prob
        if p <= 0:
            return
        for x in range(self.cfg.width):
            for y in range(self.cfg.height):
                cell = (x, y)
                if cell in self.plants:
                    continue
                if self.rng.random() < p:
                    self.plants.add(cell)

    def _step_monster(self, m: Monster) -> None:
        mdef = self.defs[m.species]
        m.age += 1

        # Age-out death.
        if m.age > mdef.max_age:
            m.hp = 0
            return

        # Passive metabolism (HP drain on interval).
        if mdef.hp_drain_interval > 0 and m.age % mdef.hp_drain_interval == 0:
            m.hp -= 1
            if m.hp <= 0:
                return

        neigh = self._neighbours(m.x, m.y)
        self.rng.shuffle(neigh)

        old_pos = m.pos
        fought = False
        moved = False

        # 1. Adjacent edible prey? Attack (stamina permitting).
        if mdef.eats and m.stamina > 0:
            for c in neigh:
                occ = self.occupied.get(c)
                if occ is None or occ.species not in mdef.eats or occ.hp <= 0:
                    continue
                outcome = resolve_combat(m, occ, self.defs)
                fought = True
                if outcome.winner is m:
                    occ.hp = 0
                    del self.occupied[c]
                    m.hp = max(1, m.hp - outcome.winner_hp_loss)
                    m.hp = min(mdef.max_hp, m.hp + mdef.kill_hp_gain)
                    m.stamina = max(0, m.stamina - 1)
                    self._move(m, c)
                    moved = True
                elif outcome.winner is occ:
                    # Attacker dies; defender takes damage but stays put.
                    m.hp = 0
                    occ.hp = max(0, occ.hp - outcome.winner_hp_loss)
                    occ.stamina = max(0, occ.stamina - 1)
                    return
                else:
                    # Tie — both die.
                    m.hp = 0
                    occ.hp = 0
                    del self.occupied[c]
                    return
                break

        # 2. Adjacent plant? Graze.
        if not fought and not moved and mdef.eats_plants:
            for c in neigh:
                if c in self.occupied or c not in self.plants:
                    continue
                self._move(m, c)
                self.plants.discard(c)
                m.hp = min(mdef.max_hp, m.hp + mdef.plant_hp_gain)
                moved = True
                break

        # 3. Pursue visible prey.
        if not fought and not moved and mdef.pursues_prey and mdef.eats and m.stamina > 0:
            prey = self._nearest_in_vision(m, mdef.eats, mdef.vision)
            if prey is not None:
                step = self._directional_step(m.pos, prey, away=False)
                if step is not None:
                    self._move(m, step)
                    moved = True

        # 4. Wander (unless sessile).
        if not fought and not moved and not mdef.sessile:
            for c in neigh:
                if c not in self.occupied:
                    self._move(m, c)
                    moved = True
                    break

        # 5. Idle stamina regen (any tick with no combat counts as rest).
        if not fought:
            m.idle_ticks += 1
            if (
                mdef.stamina_regen_interval > 0
                and m.idle_ticks >= mdef.stamina_regen_interval
                and m.stamina < mdef.max_stamina
            ):
                m.stamina = min(mdef.max_stamina, m.stamina + 1)
                m.idle_ticks = 0
        else:
            m.idle_ticks = 0

        # 6. Breed.
        if m.hp > 0:
            self._maybe_breed(m, old_pos, mdef, moved)

    def _move(self, actor, target: Cell) -> None:
        del self.occupied[actor.pos]
        actor.x, actor.y = target
        self.occupied[target] = actor

    def _target_level(self, target) -> int:
        """Effective level of an actor for targeting decisions."""
        if isinstance(target, Adventurer):
            return target.level
        return self.defs[target.species].level

    def _adv_will_engage(self, a: Adventurer, target) -> bool:
        """Mercenary rule: only attack if target is at or near own level.
        Configurable per AdventurerDef."""
        adef = self.defs[a.species]
        return self._target_level(target) <= a.level + adef.attack_max_level_offset

    def _step_adventurer(self, a: Adventurer) -> None:
        adef = self.defs[a.species]
        a.age += 1

        if a.age > adef.max_age:
            a.hp = 0
            return

        # Max HP / stamina including accumulated bonuses.
        max_hp = adef.max_hp + a.max_hp_bonus
        max_stamina = adef.max_stamina + a.max_stamina_bonus

        neigh = self._neighbours(a.x, a.y)
        self.rng.shuffle(neigh)

        fought = False
        moved = False

        # 1. Adjacent edible? Attack — but only if near own level.
        if adef.eats and a.stamina > 0:
            for c in neigh:
                occ = self.occupied.get(c)
                if occ is None or occ.species not in adef.eats or occ.hp <= 0:
                    continue
                if not self._adv_will_engage(a, occ):
                    continue
                outcome = resolve_combat(a, occ, self.defs)
                fought = True
                if outcome.winner is a:
                    occ.hp = 0
                    del self.occupied[c]
                    a.hp = max(1, a.hp - outcome.winner_hp_loss)
                    eff_max_hp = adef.max_hp + a.max_hp_bonus
                    a.hp = min(eff_max_hp, a.hp + adef.kill_hp_gain)
                    a.stamina = max(0, a.stamina - 1)
                    self._apply_kill_reward(a, occ.species)
                    self._move(a, c)
                    moved = True
                elif outcome.winner is occ:
                    a.hp = 0
                    occ.hp = max(0, occ.hp - outcome.winner_hp_loss)
                    occ.stamina = max(0, occ.stamina - 1)
                    return
                else:
                    a.hp = 0
                    occ.hp = 0
                    del self.occupied[c]
                    return
                break

        # 2. Pursue visible prey (filtered by the near-level engage rule).
        # Priority targets (e.g. Questing Knight → boss) scanned first.
        if not fought and adef.pursues_prey and adef.eats and a.stamina > 0:
            prey = None
            engage = lambda o: self._adv_will_engage(a, o)
            if adef.prefer_targets:
                preferred = adef.eats & adef.prefer_targets
                if preferred:
                    prey = self._nearest_in_vision(a, preferred, adef.vision, predicate=engage)
            if prey is None:
                prey = self._nearest_in_vision(a, adef.eats, adef.vision, predicate=engage)
            if prey is not None:
                step = self._directional_step(a.pos, prey, away=False)
                if step is not None:
                    self._move(a, step)
                    moved = True

        # 3. Wander.
        if not fought and not moved:
            for c in neigh:
                if c not in self.occupied:
                    self._move(a, c)
                    moved = True
                    break

        # 4. Idle regen (stamina + HP).
        if not fought:
            a.idle_ticks += 1
            if (
                adef.stamina_regen_interval > 0
                and a.idle_ticks % adef.stamina_regen_interval == 0
                and a.stamina < max_stamina
            ):
                a.stamina = min(max_stamina, a.stamina + 1)
            if (
                adef.hp_regen_interval > 0
                and a.idle_ticks % adef.hp_regen_interval == 0
                and a.hp < max_hp
            ):
                a.hp = min(max_hp, a.hp + 1)
        else:
            a.idle_ticks = 0

    def _apply_kill_reward(self, a: Adventurer, prey_species: str) -> None:
        """Credit the kill and boost the stat dictated by the prey's
        MonsterDef.kill_stat_reward. No-op if the prey is an adventurer or
        has no reward defined."""
        a.kills[prey_species] = a.kills.get(prey_species, 0) + 1
        prey_def = self.defs.get(prey_species)
        if not isinstance(prey_def, MonsterDef):
            return
        reward = prey_def.kill_stat_reward
        if reward == "attack":
            a.attack_bonus += 1
        elif reward == "defence":
            a.defence_bonus += 1
        elif reward == "max_hp":
            a.max_hp_bonus += 1
            a.hp += 1   # healing bonus too: new max → current rises with it
        elif reward == "max_stamina":
            a.max_stamina_bonus += 1
            a.stamina += 1
        elif reward == "all":
            # Boss reward: +1 to every stat. Per spec design principle —
            # the one monster that rewards breadth, not specialism.
            a.attack_bonus += 1
            a.defence_bonus += 1
            a.max_hp_bonus += 1
            a.max_stamina_bonus += 1
            a.hp += 1
            a.stamina += 1

    def _maybe_breed(
        self, m: Monster, vacated: Cell, mdef: MonsterDef, moved: bool
    ) -> None:
        if m.age - m.age_at_last_breed < mdef.breed_age:
            return
        if m.hp <= mdef.breed_hp_cost:
            return

        if mdef.breed_in_place:
            candidates = [c for c in self._neighbours(m.x, m.y) if c not in self.occupied]
            if not candidates:
                return
            birth_cell = self.rng.choice(candidates)
        else:
            if not moved or vacated in self.occupied:
                return
            birth_cell = vacated

        m.hp -= mdef.breed_hp_cost
        child = Monster(
            species=mdef.name,
            x=birth_cell[0],
            y=birth_cell[1],
            hp=max(1, mdef.breed_hp_cost),
            stamina=mdef.max_stamina,
        )
        self.monsters.append(child)
        self.occupied[birth_cell] = child
        m.age_at_last_breed = m.age

    def _reap(self) -> None:
        survivors_m: List[Monster] = []
        for m in self.monsters:
            if m.hp <= 0:
                if self.occupied.get(m.pos) is m:
                    del self.occupied[m.pos]
            else:
                survivors_m.append(m)
        self.monsters = survivors_m

        survivors_a: List[Adventurer] = []
        for a in self.adventurers:
            if a.hp <= 0:
                if self.occupied.get(a.pos) is a:
                    del self.occupied[a.pos]
            else:
                survivors_a.append(a)
        self.adventurers = survivors_a

    # --------------------------------------------------------------- readouts

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {"plant": len(self.plants)}
        for name in self.defs:
            out[name] = 0
        for m in self.monsters:
            out[m.species] += 1
        for a in self.adventurers:
            out[a.species] += 1
        return out

    def adventurer_stats(self) -> Dict[str, float]:
        """Aggregate readout for XP pool / levelling observation."""
        if not self.adventurers:
            return {"count": 0, "avg_level": 0.0, "max_level": 0, "total_kills": 0}
        levels = [a.level for a in self.adventurers]
        return {
            "count": len(self.adventurers),
            "avg_level": sum(levels) / len(levels),
            "max_level": max(levels),
            "total_kills": sum(a.total_kills for a in self.adventurers),
        }
