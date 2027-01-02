"""Round orchestrator.

    run_round(world, params, submissions, config) -> reports

Determinism is mandatory: the same (state, decisions, config, seed) must produce
identical output, always. That is what makes replay, golden-file testing and
dispute resolution possible (invariant I8).
"""
from __future__ import annotations

import copy

from . import cod, founding, operating
from .decisions import LOAN_DECISIONS, REGISTRY, RETURN_DECISION, Resolver
from .modules import PIPELINE

MEMO = "12.5"
RANGE = "1.3"           # range changes (ecomsim.assortment)
# Not standing settings, so never carried into the next month: research and the
# memo are this month's; a stock order, a range change and an AI investment are
# one-off moves.
NOT_CARRIED = {"12.1", MEMO, "7.1", RANGE, "11.1", "11.2", "11.3", "11.4", "11.5",
               "12.6", "12.7", RETURN_DECISION}


def carry(standing: dict, submitted: dict) -> dict:
    """Last month's settings under this month's decisions.

    The price grid merges line by line: re-pricing one product this month
    leaves every other line where it was, not back at its founding price.
    """
    merged = {k: v for k, v in standing.items() if k not in NOT_CARRIED}
    for code, value in submitted.items():
        held = merged.get(code)
        if code == "1.1" and isinstance(value, dict) and isinstance(held, dict):
            grid = {c: dict(cell or {}) for c, cell in held.items()}
            for c, cell in value.items():
                grid[c] = {**grid.get(c, {}), **(cell or {})}
            merged[code] = grid
        else:
            merged[code] = value
    return merged


def run_round(world, params, submissions: dict[str, dict],
              preset: str = "advanced",
              decision_overrides: dict | None = None,
              skip: set[str] | None = None,
              open_codes: list[str] | None = None) -> dict:
    """Advance the world by one round. Mutates `world` in place.

    From the month a game's rules v2 start (world.rules_from; 1 for a new
    game), a lever a team leaves alone keeps last month's setting instead of
    returning to its default, and each month records how many of the open
    decisions the team actually took - what decision quality is marked on.
    Before that month nothing here changes, so a month already played on the
    old rules replays exactly.
    """
    world.round += 1
    skip = skip or set()

    resolver = Resolver(preset=preset, round_=world.round,
                        overrides=decision_overrides)
    v2 = world.round >= getattr(world, "rules_from", 1)
    if open_codes is None:
        # Range changes are offered only in a game that allows them.
        open_codes = [c for c in REGISTRY if resolver.enabled(c) and resolver.unlocked(c)
                      and (c != RANGE or getattr(world, "range_changes", False))
                      and (c not in LOAN_DECISIONS or getattr(world, "loans", False))
                      and (c != operating.DECISION or getattr(world, "positioning_rules", False))
                      and (c != RETURN_DECISION or getattr(world, "supplier_returns", False))
                      and (c not in cod.DECISIONS or cod.active(world))]
    counted = [c for c in open_codes if c != MEMO]
    resolved, decisions = {}, {}
    for tid, team in world.teams.items():
        sub = submissions.get(tid, {}) or {}
        merged = sub
        if v2:
            merged = carry(getattr(team, "standing", None) or {}, sub)
        resolved[tid] = resolver.resolve(merged, founding.held_choices(team, world))
        if not cod.active(world):       # no such decisions in this game
            for c in cod.DECISIONS:
                resolved[tid].pop(c, None)
        if v2:
            team.standing = {k: v for k, v in resolved[tid].items() if k not in NOT_CARRIED}
        decisions[tid] = {
            "taken": sum(1 for c in counted if c in sub),
            "open": len(counted),
            "memo": bool(str(sub.get(MEMO) or "").strip()),
        }
    ctx: dict = {"resolved": resolved, "decisions": decisions, "rules": 2 if v2 else 1}

    if getattr(world, "engine_repairs", False):
        for tid, d in resolved.items():
            if ATTRIBUTION in (d.get("12.1") or []) and any(d.get(c) for c in ADS):
                ctx.setdefault("without_ads", {})[tid] = _without_ads(
                    world, params, ctx, tid, skip)

    for module in PIPELINE:
        name = module.__name__.rsplit(".", 1)[-1]
        if name in skip:
            continue
        module.run(world, params, ctx["resolved"], ctx)

    return ctx


ATTRIBUTION = "MR-12"
ADS = ("3.1", "3.2", "3.4")      # Meta, Google and TikTok budgets


def _without_ads(world, params, ctx, tid: str, skip: set[str]) -> float:
    """A team's net revenue this month had it bought no ads, all else equal:
    what the attribution study (MR-12) measures ads against.

    The month is played on a copy of the world as it stands, as far as the
    P&L, and only this one number leaves the copy. Everything else the team
    decided stays, the study's own price too, so nothing but the ads differs.
    Past months are only read, so the copy shares them.
    """
    shared = {id(x): x for t in world.teams.values()
              for x in (t.history, t.reports, t.founding) if x is not None}
    world = copy.deepcopy(world, shared)
    resolved = copy.deepcopy(ctx["resolved"])
    resolved[tid].update(dict.fromkeys(ADS, 0.0))
    alone = {"resolved": resolved, "decisions": ctx["decisions"], "rules": ctx["rules"]}
    for module in PIPELINE:
        name = module.__name__.rsplit(".", 1)[-1]
        if name not in skip:
            module.run(world, params, resolved, alone)
        if name == "m14_pnl":
            break
    return alone["net_revenue"][tid]


def run_game(world, params, strategy, rounds: int | None = None,
             preset: str = "advanced", skip: set[str] | None = None) -> list[dict]:
    """Run a full game against a scripted strategy. Used by the T3 suite."""
    rounds = int(rounds or params["rounds"])
    out = []
    for _ in range(rounds):
        submissions = {
            tid: strategy(world, world.round + 1, tid) for tid in world.teams
        }
        out.append(run_round(world, params, submissions, preset=preset, skip=skip))
    return out
