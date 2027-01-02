"""Positioning check: does each market position pay when earned, and not when claimed?

Eight teams run the same shop and differ only in position: price, quality and
what they spend on the brand. Seats rotate over the games.

    python tools/position_check.py            # the positioning rules
    python tools/position_check.py --rules 0  # category pools alone

Pass criteria (with the rules on):
  - a premium that is earned beats the same price merely claimed, by contribution
  - the claimed premium wins under half the orders of ordinary mainstream
  - earned premium sells fewer orders at a higher margin than mainstream
  - affordable sells more orders than mainstream; without low costs, at a lower margin
  - mainstream makes money when well run, and loses a little when ordinary
  - affordable makes money when it also costs less to run, and loses it when not
  - no position scores more than 1.25x the median viable one; each viable one stays solvent
"""
from __future__ import annotations

import argparse
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from ecomsim import bootstrap, params as P, scoring  # noqa: E402
from ecomsim.engine import run_game  # noqa: E402
from strategies.archetypes import ARCHETYPES  # noqa: E402

# price against the catalogue, and the decisions that make or fake the position
EARN = {"1.5": "premium", "8.5": "premium", "10.5": "full", "3.8": 400_000, "3.9": 550_000, "7.4": 250_000}
# Supplier A's stock is cheap and worse, so a low-cost store that is run well
# pays for quality checks. Its baskets are small, so it sets a bar to match.
LOW_COST = {"2.4": 1_500, "1.5": "economy", "10.5": "lean", "7.2": "A", "7.5": 3.0, "3.1": 330_000, "3.2": 160_000,
            "3.4": 120_000, "3.8": 150_000, "3.9": 100_000, "5.1": 0, "6.1": 120_000,
            "7.4": 250_000}
WELL_RUN = {"3.1": 330_000, "3.2": 160_000, "3.4": 120_000, "3.8": 300_000, "3.9": 300_000,
            "6.1": 120_000, "7.4": 250_000, "8.5": "branded"}
RANGE = {"affordable, low-cost (-14%)": 12}      # products; the rest sell the usual 14
POSITIONS = {
    "premium, earned (+50%)": (1.50, EARN),
    "premium, claimed (+50%)": (1.50, {"3.8": 80_000, "3.9": 0, "7.4": 0}),
    "moderate premium, earned (+30%)": (1.30, EARN),
    "mainstream, well run (+10%)": (1.10, WELL_RUN),
    "mainstream": (1.00, {}),
    # The same low price twice: once by a store that also costs less to run.
    "affordable, low-cost (-14%)": (0.86, LOW_COST),
    "affordable, costs ignored (-14%)": (0.86, {"3.8": 150_000, "3.9": 100_000, "7.4": 60_000}),
    "deep discount (-30%)": (0.70, {"1.5": "economy", "3.8": 120_000, "3.9": 80_000, "7.4": 50_000}),
}


VIABLE = ("premium, earned (+50%)", "moderate premium, earned (+30%)",
          "mainstream, well run (+10%)", "mainstream", "affordable, low-cost (-14%)")


def play(rules: int, games: int, over: dict | None = None) -> dict:
    names, out = list(POSITIONS), {n: [] for n in POSITIONS}
    for g in range(games):
        p = P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 8, **(over or {})})
        w = bootstrap.new_world(p, run_id=f"pos-{g}")
        w.full_costs = True           # as every new web game: quality, packaging, 3PL
        seat = {t: names[(i + g) % 8] for i, t in enumerate(w.teams)}
        for t, n in seat.items():
            team = w.teams[t]
            if n in RANGE:
                team.active_skus = sorted(team.active_skus, key=lambda c: -float(
                    p.sku(c)["revenue_weight"]))[:RANGE[n]]
            team.sku_prices = {c: float(p.sku(c)["list_price"]) * POSITIONS[n][0]
                               for c in (team.active_skus or [s["code"] for s in p.skus])}
        run_game(w, p, strategy=lambda w_, r, t: ARCHETYPES["balanced"](w_, r, t, 0.5)
                 | POSITIONS[seat[t]][1], rounds=12)
        for t, n in seat.items():
            h, team = w.teams[t].history, w.teams[t]
            total = lambda k: sum(x["pnl"][k] for x in h)
            card = scoring.final_score(team, p, w.teams)
            out[n].append({"orders": sum(x["orders"] for x in h),
                           "gm": st.mean(x["gross_margin_pct"] for x in h),
                           "contribution": total("contribution") / 1e6,
                           "ebitda": total("ebitda") / 1e6, "score": card["total"],
                           "insolvent": bool(card["insolvent"]),
                           "standing": getattr(team, "market_standing", None) or 0.0})
    return out


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--rules", type=int, default=1)
    a.add_argument("--games", type=int, default=16)
    a.add_argument("--set", action="append", default=[])
    args = a.parse_args()
    got = play(args.rules, args.games, {k: float(v) for k, v in (x.split("=") for x in args.set)})
    m = {n: {k: st.mean(r[k] for r in rows) for k in rows[0]} for n, rows in got.items()}
    print(f"{'position':33}{'orders':>8}{'gross m.':>9}{'contrib M':>10}{'EBITDA M':>9}"
          f"{'score':>7}{'insolv.':>8}{'standing':>9}")
    for n, x in m.items():
        print(f"{n:33}{x['orders']:8,.0f}{x['gm']:9.1%}{x['contribution']:10.1f}{x['ebitda']:9.1f}"
              f"{x['score']:7.1f}{x['insolvent']:8.0%}{x['standing']:9.0%}")
    if not args.rules:
        return 0
    e, c, main_, aff = (m[k] for k in ("premium, earned (+50%)", "premium, claimed (+50%)",
                                       "mainstream", "affordable, low-cost (-14%)"))
    well = m["mainstream, well run (+10%)"]
    careless = m["affordable, costs ignored (-14%)"]
    med = st.median(m[n]["score"] for n in VIABLE)
    best = max(m, key=lambda n: m[n]["score"])
    checks = [
        ("earning a premium beats claiming it", e["contribution"] > c["contribution"]),
        ("a claimed premium wins under half of mainstream's orders",
         c["orders"] < 0.5 * main_["orders"]),
        ("earned premium: fewer orders, higher margin",
         e["orders"] < main_["orders"] and e["gm"] > main_["gm"]),
        ("affordable: more orders than mainstream", aff["orders"] > main_["orders"]),
        ("the same low price without low costs: a lower margin", careless["gm"] < main_["gm"]),
        (f"no position dominates ({best} {m[best]['score']:.1f} vs median {med:.1f})",
         m[best]["score"] <= 1.25 * med),
        ("a well-run mainstream store makes money", well["ebitda"] > 0),
        ("an ordinary one loses a little, not a lot", -5 < main_["ebitda"] < 0),
        ("a low-cost affordable store makes money", aff["ebitda"] > 0),
        ("a low price without low costs loses money", careless["ebitda"] < -5),
        ("low cost does not beat an earned premium", aff["score"] < e["score"]),
        ("viable positions stay solvent", max(m[n]["insolvent"] for n in VIABLE) <= 0.1),
    ]
    for name, ok in checks:
        print("  PASS " if ok else "  FAIL ", name)
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
