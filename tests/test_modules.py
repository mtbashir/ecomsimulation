"""Learning modules (docs/19-modules.md).

The e-commerce modules must reproduce the old presets exactly, every decision
must carry a function and depth, and a non-preset module must run a full game.
"""
from __future__ import annotations

import pytest

from ecomsim import bootstrap, params as P
from ecomsim.decisions import FUNCTIONS, REGISTRY, TAGS, Resolver
from ecomsim.engine import run_game
from ecomsim.learning_modules import MODULES, get_module

PRESET_KEYS = ("foundation", "standard", "advanced", "expert")


def test_every_decision_has_a_function_and_depth():
    assert set(TAGS) == set(REGISTRY)
    for code, spec in REGISTRY.items():
        assert spec.function in FUNCTIONS, code
        assert spec.depth in (1, 2, 3), code


@pytest.mark.parametrize("key", PRESET_KEYS)
def test_ecommerce_modules_match_the_old_presets(key):
    module = get_module(key)
    for code, spec in REGISTRY.items():
        assert module.enables(code) == (key in spec.presets), (key, code)


def test_every_function_has_a_core_lever():
    for function in FUNCTIONS:
        assert any(s.function == function and s.depth == 1 for s in REGISTRY.values()), function


def test_strategy_module_gives_one_core_level_per_function():
    module = get_module("strategy")
    codes = module.decisions()
    assert all(REGISTRY[c].depth == 1 for c in codes)
    assert {REGISTRY[c].function for c in codes} == set(FUNCTIONS)


def test_withdrawn_decisions_stay_off_in_every_module():
    withdrawn = [c for c, s in REGISTRY.items() if not s.presets]
    for module in MODULES.values():
        assert not any(module.enables(c) for c in withdrawn), module.key


def test_resolver_uses_the_module_default_for_levers_teams_do_not_control():
    resolved = Resolver(preset="strategy", round_=6).resolve({"3.2": 999_999, "3.1": 123_456})
    assert resolved["3.1"] == 123_456                                   # core lever: the team's value
    assert resolved["3.2"] == REGISTRY["3.2"].default_when_disabled     # not in the module


def test_unknown_module_is_refused():
    with pytest.raises(ValueError):
        get_module("no-such-module")


def test_a_full_game_runs_under_the_strategy_module():
    p = P.load()
    world = bootstrap.new_world(p, run_id="strategy-module")
    run_game(world, p, strategy=lambda w, r, t: {}, rounds=12, preset="strategy")
    assert all(len(t.history) == 12 for t in world.teams.values())
