"""Sanity tests — not exhaustive, just catch the dumb breakages."""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vitas.sim import Adventurer, Monster, SimConfig, World, resolve_combat
from vitas.sim.config import SPRINT1_MONSTERS, SPRINT2_ADVENTURERS, SPRINT3_MONSTERS


def _mono_monster_config(seed: int, species: str, count: int) -> SimConfig:
    """Config with all sprint3 monsters defined (zero count) except one.
    Satisfies the eats-validation for adventurers that reference the full roster."""
    return SimConfig(
        seed=seed,
        monsters=[
            replace(m, initial_count=count if m.name == species else 0)
            for m in SPRINT3_MONSTERS
        ],
        adventurers=[],
    )


def _hunter_only_config(seed: int, count: int) -> SimConfig:
    return _mono_monster_config(seed, "hunter", count)


def _skitterer_only_config(seed: int, count: int) -> SimConfig:
    return _mono_monster_config(seed, "skitterer", count)


def test_deterministic():
    a = World(SimConfig(seed=7))
    b = World(SimConfig(seed=7))
    for _ in range(300):
        a.step()
        b.step()
    assert a.counts() == b.counts()


def test_occupied_invariant():
    w = World(SimConfig(seed=1))
    for _ in range(150):
        w.step()
        for m in w.monsters:
            assert w.occupied.get(m.pos) is m
        for a in w.adventurers:
            assert w.occupied.get(a.pos) is a
        assert len(w.occupied) == len(w.monsters) + len(w.adventurers)


def test_no_phantom_monsters_after_kill():
    w = World(SimConfig(seed=2))
    for _ in range(100):
        w.step()
        for cell, occ in w.occupied.items():
            assert occ.hp > 0
            assert occ.pos == cell


def test_hunter_starves_without_prey():
    # No skitterers, HP drains, HP surplus required to breed — hunters die off.
    w = World(_hunter_only_config(seed=3, count=20))
    for _ in range(600):
        w.step()
    assert w.counts()["hunter"] == 0


def test_skitterer_population_grows_without_predators():
    w = World(_skitterer_only_config(seed=4, count=30))
    start = w.counts()["skitterer"]
    for _ in range(40):
        w.step()
    assert w.counts()["skitterer"] > start


def test_resolve_combat_hunter_beats_skitterer():
    cfg = SimConfig()
    defs = {m.name: m for m in cfg.monsters}
    h = Monster(species="hunter", x=0, y=0, hp=defs["hunter"].max_hp, stamina=4)
    s = Monster(species="skitterer", x=1, y=0, hp=defs["skitterer"].max_hp, stamina=1)
    outcome = resolve_combat(h, s, defs)
    assert outcome.winner is h
    # Hunter kills skitterer in 1 tick; takes 1 damage.
    assert outcome.winner_hp_loss == 1


def test_resolve_combat_tie_possible():
    # Construct a symmetric fight to verify the tie branch works.
    cfg = SimConfig()
    defs = {m.name: m for m in cfg.monsters}
    a = Monster(species="hunter", x=0, y=0, hp=3, stamina=4)
    b = Monster(species="hunter", x=1, y=0, hp=3, stamina=4)
    outcome = resolve_combat(a, b, defs)
    assert outcome.winner is None


def test_adventurer_levels_up_on_kill():
    """Mercenary adjacent to a skitterer kills it, gains +1 max_stamina bonus
    (skitterer's kill_stat_reward), and level goes from 1 to 2."""
    monsters = [replace(m, initial_count=0) for m in SPRINT3_MONSTERS]
    cfg = SimConfig(
        seed=0,
        monsters=monsters,
        adventurers=[replace(SPRINT2_ADVENTURERS[0], initial_count=0)],
    )
    w = World(cfg)
    adv = Adventurer(species="mercenary", x=5, y=5, hp=7, stamina=4)
    w.adventurers.append(adv)
    w.occupied[(5, 5)] = adv
    prey = Monster(species="skitterer", x=6, y=5, hp=3, stamina=1)
    w.monsters.append(prey)
    w.occupied[(6, 5)] = prey

    before_level = adv.level
    w.step()

    assert prey.hp <= 0, "skitterer should be dead"
    assert adv.total_kills == 1
    assert adv.level == before_level + 1
    # Skitterer kill_stat_reward = max_stamina (spec-canonical Wind Sprite).
    assert adv.max_stamina_bonus == 1


def test_adventurer_combat_uses_bonuses():
    """A boosted adventurer should hit harder and win fights a base-stat
    adventurer would tie or lose."""
    cfg = SimConfig()
    defs = dict(cfg.monsters[0].__class__.__mro__ and {})  # satisfy type; rebuild below
    defs = {m.name: m for m in cfg.monsters}
    for a in cfg.adventurers:
        defs[a.name] = a
    boosted = Adventurer(species="mercenary", x=0, y=0, hp=5, stamina=4,
                         attack_bonus=5)
    hunter = Monster(species="hunter", x=1, y=0, hp=6, stamina=4)
    outcome = resolve_combat(boosted, hunter, defs)
    assert outcome.winner is boosted


def test_determinism_with_adventurers():
    a = World(SimConfig(seed=9))
    b = World(SimConfig(seed=9))
    for _ in range(200):
        a.step()
        b.step()
    assert a.counts() == b.counts()
    assert a.adventurer_stats() == b.adventurer_stats()


def test_lurker_is_sessile():
    """Lurker should never move. Place one and check position is stable
    across many ticks (as long as it doesn't get killed or eat adjacent prey)."""
    monsters = [replace(m, initial_count=0) for m in SPRINT3_MONSTERS]
    cfg = SimConfig(
        seed=0,
        monsters=monsters,
        adventurers=[replace(SPRINT2_ADVENTURERS[0], initial_count=0)],
    )
    w = World(cfg)
    lurker = Monster(species="lurker", x=10, y=10, hp=10, stamina=2)
    w.monsters.append(lurker)
    w.occupied[(10, 10)] = lurker
    for _ in range(50):
        w.step()
    assert lurker.pos == (10, 10), f"lurker moved to {lurker.pos}"


def test_boss_kill_grants_all_stats():
    """Killing a boss should grant +1 to attack, defence, max_hp, and max_stamina."""
    monsters = [replace(m, initial_count=0) for m in SPRINT3_MONSTERS]
    cfg = SimConfig(
        seed=0,
        monsters=monsters,
        adventurers=[replace(SPRINT2_ADVENTURERS[0], initial_count=0)],
    )
    w = World(cfg)
    # Adventurer strong enough to one-shot the boss for the test. Pre-seed
    # kills so effective level clears the engagement gate for a level-5 boss.
    adv = Adventurer(
        species="mercenary", x=5, y=5, hp=100, stamina=20,
        attack_bonus=50, kills={"skitterer": 10},
    )
    w.adventurers.append(adv)
    w.occupied[(5, 5)] = adv
    boss = Monster(species="boss", x=6, y=5, hp=15, stamina=6)
    w.monsters.append(boss)
    w.occupied[(6, 5)] = boss

    w.step()

    assert boss.hp <= 0
    assert adv.attack_bonus == 51      # started at 50, +1 from boss
    assert adv.defence_bonus == 1
    assert adv.max_hp_bonus == 1
    assert adv.max_stamina_bonus == 1   # kills dict pre-seed didn't set bonus; +1 from boss
