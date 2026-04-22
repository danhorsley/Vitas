"""All simulation tunables live here. One place to sweep when tuning.

Design locks (sprint 1):
  * 5-int stat model per spec: attack, defence, hp, stamina, level. HP doubles
    as "energy" — passive drain over time, restored on kill. Stamina gates
    engagements-per-rest.
  * Monsters-are-XP-tokens (the zero-sum pool). No scalar XP reservoir.
  * Sprint 1 roster: Skitterer + Hunter only. No adventurers, no player.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, List, Tuple


@dataclass(frozen=True)
class MonsterDef:
    name: str
    initial_count: int

    # 5-stat model --------------------------------------------------------
    attack: int
    defence: int
    max_hp: int
    max_stamina: int
    level: int

    # Lifecycle -----------------------------------------------------------
    breed_age: int             # ticks alive before reproducing (resets after breed)
    breed_hp_cost: int         # HP transferred to child; parent needs hp > this
    max_age: int               # dies on reaching this age

    # Metabolism ----------------------------------------------------------
    hp_drain_interval: int = 0     # -1 HP every N ticks (0 = no passive drain)
    kill_hp_gain: int = 0          # +HP on a successful kill (capped at max_hp)
    plant_hp_gain: int = 0         # +HP on eating a plant (capped at max_hp)
    hp_regen_interval: int = 0    # +1 HP per N idle (non-combat) ticks
    stamina_regen_interval: int = 0  # +1 stam per N idle (non-combat) ticks

    # Behaviour (one flag per archetype) ---------------------------------
    vision: int = 0                            # Chebyshev radius for pursuit
    pursues_prey: bool = False                 # step toward visible prey
    eats: FrozenSet[str] = frozenset()         # species this one will attack
    eats_plants: bool = False                  # forages on plant cells
    sessile: bool = False                      # no wandering; only moves to fight
    breed_in_place: bool = False               # can spawn into any empty neighbour

    # XP loot table -------------------------------------------------------
    # Which stat an adventurer gains +1 to on killing this monster. One of
    # "attack", "defence", "max_hp", "max_stamina", "all", or "" for none.
    kill_stat_reward: str = ""

    color: Tuple[int, int, int] = (200, 200, 200)


@dataclass(frozen=True)
class AdventurerDef:
    """NPC adventurer archetype. Shares the 5-int stat model with monsters
    and uses the same combat resolver, but doesn't breed — instead gains
    stat bonuses on kill per MonsterDef.kill_stat_reward."""
    name: str
    initial_count: int

    # 5-stat model (base values; bonuses accumulate on the Adventurer instance)
    attack: int
    defence: int
    max_hp: int
    max_stamina: int
    level: int                # starting level; effective level = 1 + total_kills

    # Lifecycle / healing
    max_age: int              # permadeath at this age
    hp_regen_interval: int = 0
    stamina_regen_interval: int = 0
    kill_hp_gain: int = 0     # +HP on successful kill (capped at effective max_hp)

    # Behaviour
    vision: int = 0
    pursues_prey: bool = False
    eats: FrozenSet[str] = frozenset()

    # Engage targets only if target.level <= self.level + max_level_offset.
    # Mercenary has offset=0 (near-level only — grinds skitterers first,
    # hunts hunters once it's levelled up). Raise for bolder archetypes.
    attack_max_level_offset: int = 0

    # Priority targets for pursuit. When non-empty, the adventurer scans
    # vision for these species first, falling back to `eats` if none are
    # visible. Questing Knight uses this to home in on bosses.
    prefer_targets: FrozenSet[str] = frozenset()

    color: Tuple[int, int, int] = (100, 150, 255)


# Sprint 1 roster — two monsters only. Tune these until oscillation is stable.
SPRINT1_MONSTERS: List[MonsterDef] = [
    MonsterDef(
        # Cannon fodder. Low stats, fast breeder, no attack behaviour — dies
        # only to predation or old age. Deals 1 damage if attacked (floor rule).
        name="skitterer",
        initial_count=60,
        attack=1,
        defence=0,
        max_hp=3,
        max_stamina=1,
        level=1,
        breed_age=8,
        breed_hp_cost=2,        # HP-gated breeding; skitterer must be well-fed
        max_age=40,
        hp_drain_interval=6,    # passive metabolism; starves without forage
        plant_hp_gain=2,        # one plant = enough for one breed
        eats_plants=True,
        breed_in_place=True,
        kill_stat_reward="max_stamina",   # spec-canonical Wind Sprite → stamina
        color=(220, 200, 90),
    ),
    MonsterDef(
        # Pursuit predator. HP drains passively (metabolism); replenished on
        # kill. Needs hp surplus to breed — ties reproduction to hunting
        # success, which is the coupling that lets the two populations
        # oscillate rather than grow independently.
        name="hunter",
        initial_count=10,
        attack=3,
        defence=1,
        max_hp=6,
        max_stamina=4,
        level=2,
        breed_age=40,
        breed_hp_cost=4,
        max_age=50,
        hp_drain_interval=5,
        kill_hp_gain=3,
        stamina_regen_interval=6,
        vision=2,
        pursues_prey=True,
        eats=frozenset({"skitterer"}),
        kill_stat_reward="attack",       # spec-canonical Fire Drake → attack
        color=(210, 70, 70),
    ),
]


# Sprint 3 adds Lurker + Boss — fills out the stat-reward table so NPC
# adventurers can grow in every dimension instead of snowballing one stat.
SPRINT3_MONSTERS: List[MonsterDef] = list(SPRINT1_MONSTERS) + [
    MonsterDef(
        # Sessile ambush predator. Never moves; attacks anything adjacent.
        # High defence makes it a wall — mercs below a certain attack floor
        # can't scratch it. This is the mortality vector for mid-level mercs
        # who engage too early.
        name="lurker",
        initial_count=8,
        attack=2,
        defence=4,
        max_hp=10,
        max_stamina=2,
        level=3,
        breed_age=50,
        breed_hp_cost=3,
        max_age=200,
        hp_drain_interval=12,
        kill_hp_gain=4,
        vision=1,
        pursues_prey=False,
        eats=frozenset({"skitterer", "hunter"}),
        sessile=True,
        breed_in_place=True,
        kill_stat_reward="defence",       # spec-canonical Armoured Golem
        color=(120, 80, 140),
    ),
    MonsterDef(
        # Rare apex. High stats across the board, slow breeder. Drops +1 to
        # all stats on kill (handled specially in _apply_kill_reward). Breeds
        # slowly so the population stays rare but doesn't die off entirely.
        name="boss",
        initial_count=3,
        attack=5,
        defence=3,
        max_hp=15,
        max_stamina=6,
        level=5,
        breed_age=250,
        breed_hp_cost=6,
        max_age=800,
        hp_drain_interval=20,
        kill_hp_gain=5,
        stamina_regen_interval=10,
        vision=2,
        pursues_prey=True,
        eats=frozenset({"skitterer"}),     # apex; doesn't cull mid-tier monsters
        kill_stat_reward="all",
        color=(180, 40, 200),
    ),
]


# Sprint 2 adventurer roster — start with one archetype to validate XP flow.
SPRINT2_ADVENTURERS: List[AdventurerDef] = [
    AdventurerDef(
        # Impulsive hunter. Aggressively pursues any monster in vision,
        # attacks adjacent prey at or below own level. Permadeath.
        name="mercenary",
        initial_count=8,
        attack=4,
        defence=1,
        max_hp=7,
        max_stamina=4,
        level=1,
        max_age=5000,            # effectively ambient; they die to combat, not age
        hp_regen_interval=6,     # heals +1 per 6 idle ticks
        stamina_regen_interval=4,
        kill_hp_gain=1,          # small second wind — keeps attrition real
        vision=3,
        pursues_prey=True,
        eats=frozenset({"skitterer", "hunter", "lurker", "boss"}),
        color=(100, 150, 255),
    ),
]


# Sprint 3 adventurer roster — adds Questing Knight, the boss-hunter.
SPRINT3_ADVENTURERS: List[AdventurerDef] = list(SPRINT2_ADVENTURERS) + [
    AdventurerDef(
        # Boss-targeter. Higher base stats than mercenary; pursues bosses
        # with priority, engages anything up to 5 levels above own. This is
        # the NPC that actually lands boss kills — mercenaries are stat-
        # starved on the skitterer-and-hunter diet and can't survive boss
        # fights. Exists specifically to make the "NPCs claim boss kills"
        # loop in the design spec manifest.
        name="questing_knight",
        initial_count=2,
        attack=7,
        defence=2,
        max_hp=15,
        max_stamina=5,
        level=1,
        max_age=5000,
        hp_regen_interval=4,
        stamina_regen_interval=4,
        kill_hp_gain=2,
        vision=4,
        pursues_prey=True,
        eats=frozenset({"skitterer", "hunter", "lurker", "boss"}),
        attack_max_level_offset=5,
        prefer_targets=frozenset({"boss"}),
        color=(220, 200, 80),
    ),
]


DEFAULT_MONSTERS: List[MonsterDef] = SPRINT3_MONSTERS


@dataclass
class SimConfig:
    width: int = 60
    height: int = 40
    seed: int = 0

    # Plants — the regrowing base resource that gives skitterers carrying
    # capacity below grid saturation. Without this the 2-species system
    # collapses to extinction (no density-dependent brake on hunter growth).
    plant_initial_density: float = 0.4
    plant_regrow_prob: float = 0.02

    monsters: List[MonsterDef] = field(
        default_factory=lambda: list(DEFAULT_MONSTERS)
    )
    adventurers: List[AdventurerDef] = field(
        default_factory=lambda: list(SPRINT3_ADVENTURERS)
    )
