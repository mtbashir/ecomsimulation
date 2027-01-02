"""Category choice check (I14): no range choice dominates, and a niche stays viable.

With category demand pools (params: category_pools) a store competes only in
the categories it sells. This plays games in which every team runs the same
balanced strategy and differs only in its range, rotating ranges across seats,
and compares orders and scores by range.

    python tools/category_check.py                 # category pools on
    python tools/category_check.py --pools 0       # the old single pool

Pass criteria (with pools on):
  - no range's mean score is more than 1.25x the median range's
  - every range stays solvent in every game
  - the smallest range (one category) reaches at least 60% of the median's orders
"""
from __future__ import annotations

import argparse
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from ecomsim import bootstrap, mix, params as P, scoring  # noqa: E402
from ecomsim.engine import run_game  # noqa: E402
from strategies.archetypes import ARCHETYPES  # noqa: E402


def ranges(p) -> dict[str, list[str]]:
    by_cat: dict[str, list[str]] = {}
    for s in p.skus:
        by_cat.setdefault(str(s["category"]), []).append(s["code"])
    default = [s["code"] for s in bootstrap._active_skus(p)]
    skin, hair, hyg, home, baby = (by_cat[c] for c in (
        "skincare", "haircare", "hygiene", "homecare", "baby"))
    # Every range a founding team can really choose: 12 to 18 products.
    return {
        "default (14)": default,
        "beauty-led (12)": skin + hair + hyg[:3],
        "everyday, no skincare (15)": hair + hyg + home + baby,
        "home-led (12)": home + hyg + baby + hair[:1],
        "personal care, no home (14)": skin + hair + hyg,
        "broad (18)": skin + hair + hyg + home,
    }


# Rupee spending a sensible team sizes to its business: marketing, CRM, QA.
SPEND = ("3.1", "3.2", "3.4", "3.8", "3.9", "6.1", "7.4")


def value_index(p, codes: list[str], default: list[str]) -> float:
    """A range's average unit price against the default range's, by weight."""
    def avg(cs):
        w = {c: float(p.sku(c)["revenue_weight"]) for c in cs}
        return sum(w[c] * float(p.sku(c)["list_price"]) for c in cs) / sum(w.values())
    return avg(codes) / avg(default)


def set_range(team, p, codes: list[str]) -> None:
    """Give a team this range, with opening stock and the order on its way
    split and sized for it, as founding does."""
    pools = bool(p["category_pools"])
    before = mix.units_per_order(team, p)
    team.active_skus = list(codes)
    if pools:
        team.basket_factor = mix.range_basket_factor(codes, p, team.shopper_budget)
    scale = mix.units_per_order(team, p) / before
    shares = mix.expected_shares(codes, p, pools, team.shopper_budget)

    def split(units):
        return {c: units * scale * s for c, s in shares.items()}

    team.inventory = split(sum(team.inventory.values()))
    for po in team.open_pos:
        po["units"] = split(sum(po["units"].values()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pools", type=int, default=1)
    ap.add_argument("--games", type=int, default=24)
    ap.add_argument("--sized", type=int, default=1,
                    help="1: each team scales its spending to its range's order value")
    ap.add_argument("--set", action="append", default=[], help="parameter=value")
    args = ap.parse_args()

    p = P.load({"category_pools": args.pools, "n_teams": 6,
                **{k: float(v) for k, v in (x.split("=") for x in args.set)}})
    names = list(ranges(p))
    scores = {n: [] for n in names}
    orders = {n: [] for n in names}
    insolvent = {n: 0 for n in names}
    balanced = ARCHETYPES["balanced"]
    value = {n: value_index(p, ranges(p)[n], ranges(p)["default (14)"]) for n in names}
    seats: dict[str, str] = {}

    def strategy(w, r, tid, v):
        d = balanced(w, r, tid, v)
        if args.sized:
            k = value[seats[tid]]
            for code in SPEND:
                if isinstance(d.get(code), (int, float)) and not isinstance(d.get(code), bool):
                    d[code] = d[code] * k
        return d

    for game in range(args.games):
        world = bootstrap.new_world(p, run_id=f"cat-{game}")
        seat = {tid: names[(i + game) % len(names)] for i, tid in enumerate(world.teams)}
        seats.update(seat)
        for tid, name in seat.items():
            set_range(world.teams[tid], p, ranges(p)[name])
        run_game(world, p, strategy=lambda w, r, t: strategy(w, r, t, 0.5), rounds=12)
        for tid, name in seat.items():
            team = world.teams[tid]
            sc = scoring.final_score(team, p, world.teams)
            scores[name].append(sc["total"])
            orders[name].append(sum(h["orders"] for h in team.history))
            insolvent[name] += bool(sc["insolvent"])

    print(f"category pools {'ON' if args.pools else 'OFF'}, {args.games} games, 6 teams, "
          f"balanced strategy{', spend sized to range value' if args.sized else ''}")
    print(f"{'range':28} {'score':>6} {'orders (12 months)':>20} {'insolvent':>10}")
    means = {n: st.mean(scores[n]) for n in names}
    mean_orders = {n: st.mean(orders[n]) for n in names}
    for n in sorted(names, key=lambda n: -means[n]):
        print(f"{n:28} {means[n]:6.1f} {mean_orders[n]:20,.0f} {insolvent[n]:10d}")

    median_score = st.median(means.values())
    median_orders = st.median(mean_orders.values())
    best = max(means.values())
    smallest = min(mean_orders, key=mean_orders.get)
    checks = [
        ("no range dominates (best <= 1.25x median)", best <= 1.25 * median_score,
         f"best {best:.1f} vs median {median_score:.1f}"),
        ("every range solvent", not any(insolvent.values()), str(insolvent)),
        ("smallest range reaches 60% of median orders",
         mean_orders[smallest] >= 0.6 * median_orders,
         f"{smallest}: {mean_orders[smallest]:,.0f} vs median {median_orders:,.0f}"),
    ]
    ok = True
    for label, passed, detail in checks:
        ok &= passed
        print(f"  {'PASS' if passed else 'FAIL'}  {label}: {detail}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
