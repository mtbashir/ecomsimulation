"""How a segment weighs a store's price against what its brand has earned.

The consumer-goods market rules agreed on 24 December 2026 (docs/03,
mechanism 9). A customer compares a price with what the brand seems worth, not
with the market average alone:

- a brand's *standing* (0 to 1) is earned from quality, creatives, brand
  spending, delivery and service together, over about four months, and fades without them;
- standing moves the price each segment accepts, from its limit for an unproven
  brand to its limit for one that has fully earned its place;
- at or under that price nothing is lost; above it, losses accelerate;
- customers also know what a store like this one should charge, and remember for
  a year how far above it the store has been (`judge_prices`, mechanism 14).

It replaces every other price response in demand: the price terms in M7, the
category price drop, and the price multiplier on conversion in M8.
"""
from __future__ import annotations

import math

# What the AI rivals charge against the catalogue, and the standing they hold.
# Assumptions, by what each is called on the roster (bootstrap.AI_ROSTER).
RIVALS = {"inc_a": (0.92, 0.30), "inc_b": (1.20, 0.45), "inc_c": (0.85, 0.20),
          "inc_d": (1.35, 0.50), "inc_e": (1.00, 0.35), "inc_f": (0.95, 0.30)}
PILLARS = ("quality", "creatives", "brand", "delivery", "service")
ABOVE = 0.01           # a gap worth telling a team about; below it is rounding
NEW_BRAND, RUNNING_BRAND = 0.15, 0.40        # where a founded / running store starts


def _between(x: float, lo: float, hi: float) -> float:
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def pillars(team, params) -> dict[str, float]:
    """The five things standing is earned from, each from 0 to 1."""
    from . import operating
    spent = (list(team.brand_spend_history) or [0.0])[-3:]
    return {
        "quality": _between(team.quality_actual, 0.40, 0.90),
        "creatives": _between(team.creative_quality, 0.20, 0.80),
        "brand": min(1.0, sum(spent) / len(spent) / params["standing_brand_spend"]),
        "service": operating.service_score(operating.running_now(team), params),
        # Last month's deliveries; nothing is known of them in month 1.
        "delivery": _between(team.delivery_actual, 0.45, 0.95) if team.history else 0.5,
    }


def earned(p: dict[str, float]) -> float:
    """Half the average of the five, half the weakest: one gap holds a brand back."""
    return 0.5 * min(p.values()) + 0.5 * sum(p.values()) / len(p)


def update(world, params, ctx) -> None:
    """Move each store's standing towards what this month's work deserves."""
    for tid, team in world.teams.items():
        now = getattr(team, "market_standing", None)
        if now is None:
            now = NEW_BRAND if getattr(team, "founding", None) else RUNNING_BRAND
        parts = pillars(team, params)
        target = earned(parts)
        discount = float(ctx.get("discount", {}).get(tid, 0.0) or 0.0)
        shelf = ctx.get("price_index", {}).get(tid, 1.0) / max(1 - discount, 0.1)
        if shelf > 1.10:              # a premium claim, sold on discount
            target *= 1 - min(0.5, discount)
        rate = params["standing_build" if target > now else "standing_fade"]
        team.market_standing = now + rate * (target - now)
        ctx.setdefault("standing", {})[tid] = team.market_standing
        ctx.setdefault("standing_parts", {})[tid] = parts


def _shelf(team, params, d) -> dict[str, tuple[float, float]]:
    """Category -> (net price against the catalogue, its weight in rupees)."""
    from . import mix
    paid: dict[str, float] = {}
    size: dict[str, float] = {}
    for code in mix.active(team, params):
        sku = params.sku(code)
        cat, listed = str(sku["category"]), float(sku["list_price"])
        w = float(sku["revenue_weight"]) * listed
        paid[cat] = paid.get(cat, 0.0) + w * mix.unit_net_price(team, params, d, code) / listed
        size[cat] = size.get(cat, 0.0) + w
    return {c: (paid[c] / size[c], size[c]) for c in paid if size[c] > 0}


def _tier(score: float) -> str:
    """The quality tier nearest to what the store sources (M0's quality_tier)."""
    from .modules.m00_resolve import TIER_SCORE
    return min(TIER_SCORE, key=lambda t: abs(TIER_SCORE[t] - score))


def fair_price(standing: float, tier: str, others, params) -> tuple[float, float | None]:
    """What a store like this should charge against the catalogue, and what
    similar stores do charge (None when no other store resembles it).

    Half what the store is worth, from its quality tier and earned standing, and
    up to half the prices of the other sellers, each counted by how close it is
    in standing and tier. `others` is a list of (price, standing, tier).
    """
    worth = params[f"price_worth_{tier}"]
    if worth > 0:                  # a premium is earned; a cheap tier is just cheap
        worth *= _between(standing, params["price_worth_from"], params["price_worth_full"])
    worth += 1
    close = [(math.exp(-((standing - s) / params["price_peer_similarity"]) ** 2)
              * (1.0 if t == tier else params["price_peer_other_tier"]), p)
             for p, s, t in others]
    total = sum(w for w, _ in close)
    if total <= 1e-6:
        return worth, None
    similar = sum(w * p for w, p in close) / total
    lean = params["price_peer_weight"] * min(1.0, total)
    return worth * (1 - lean) + similar * lean, similar


def judge_prices(world, params, ctx) -> None:
    """Each store's price against its fair one, and the customers that costs.

    Each category is judged on its own, so a cheap one cannot hide a dear one.
    The first part of a gap is noticed slowly: it joins the memory, and the other
    price terms do not see it. The rest is noticed at once, on top of them.
    Delivery fees stay out: they act at once, through price_ratios.
    """
    strength = params["price_memory_strength"]
    if strength <= 0:
        return
    shelves = {tid: _shelf(team, params, ctx["resolved"][tid])
               for tid, team in world.teams.items()}
    sellers = {}
    for tid, team in world.teams.items():
        rupees = sum(w for _, w in shelves[tid].values())
        sellers[tid] = (sum(p * w for p, w in shelves[tid].values()) / rupees if rupees else 1.0,
                        team.market_standing, _tier(ctx["quality_tier"][tid]))
    for inc in world.incumbents:
        sellers[inc["id"]] = (*RIVALS.get(inc["id"], (1.0, 0.4)), "standard")
    months = int(params["price_memory_months"])
    for tid, team in world.teams.items():
        price, standing, tier = sellers[tid]
        fair, similar = fair_price(standing, tier, [x for t, x in sellers.items() if t != tid],
                                   params)
        over = {c: max(0.0, math.log(max(p, 0.01) / fair)) for c, (p, _) in shelves[tid].items()}
        rupees = sum(w for _, w in shelves[tid].values()) or 1.0
        gap = sum(over[c] * w for c, (_, w) in shelves[tid].items()) / rupees
        slow = min(gap, params["price_slow_part"])
        team.price_gaps = [*(getattr(team, "price_gaps", None) or []), slow][-months:]
        memory = sum(team.price_gaps) / months
        ctx.setdefault("price_view", {})[tid] = {
            "price": price, "fair": fair, "similar": similar, "gap": gap, "slow": slow,
            "over": over,
            "kept": math.exp(-strength * memory - params["price_shock"] * (gap - slow))}


def felt(ctx, tid: str) -> tuple[float, float]:
    """(what the other price terms see of a price, share of customers kept).
    (1, 1) in a game without price memory. Whoever reads a store's price takes
    the first into terms() or keep() and applies the second once."""
    view = ctx.get("price_view", {}).get(tid)
    return (math.exp(-view["slow"]), view["kept"]) if view else (1.0, 1.0)


def price_ratios(world, cat_skus, params, ctx) -> dict[str, float]:
    """Each store's net price in a category against the market's.

    Like for like, product by product against the catalogue. The market is half
    the usual (catalogue) price and half what the other sellers charge now, so
    a whole class pricing high does not make high prices normal.
    """
    from . import mix
    rel = {inc["id"]: RIVALS.get(inc["id"], (1.0, 0.4))[0] for inc in world.incumbents}
    for tid, team in world.teams.items():
        sold = [c for c in mix.active(team, params) if c in cat_skus]
        if sold:
            w = sum(cat_skus[c] for c in sold) or 1.0
            rel[tid] = sum(cat_skus[c] * mix.unit_net_price(team, params, ctx["resolved"][tid], c)
                           / float(params.sku(c)["list_price"]) for c in sold) / w
            # Shoppers compare what they pay in all, delivery included.
            rel[tid] *= ctx.get("delivery_terms", {}).get(tid, {}).get("price_factor", 1.0)
    total, n, anchor = sum(rel.values()), len(rel), params["price_anchor"]
    return {t: r / max(anchor + (1 - anchor) * ((total - r) / (n - 1) if n > 1 else 1.0), 0.05)
            for t, r in rel.items()}


def acceptable(standing: float, seg) -> float:
    """The highest price, against the market's, this segment accepts."""
    lo, hi = float(seg["accept_new"]), float(seg["accept_earned"])
    return 1 + lo + max(0.0, min(1.0, standing)) * (hi - lo)


def keep(price: float, standing: float, seg, params) -> float:
    """Share of the segment that stays at this price."""
    over = max(0.0, price / acceptable(standing, seg) - 1)
    return math.exp(-params["over_price_curve"] * over ** 2)


def offer_pull(prices: dict[str, float], standing: float, params) -> float:
    """The pull of a store's offer on the whole market against an ordinary
    store's: market price, a steady store's standing. 1.0 is ordinary."""
    if not prices:
        return 1.0
    price = sum(prices.values()) / len(prices)
    steady = params["steady_standing"]
    pull = lambda p, s: sum(float(g["share"]) * math.exp(sum(terms(p, s, g, params).values())
                            - float(g["worth_pull"]) * steady) for g in params.segments)
    return pull(price, standing) / pull(1.0, steady)


def terms(price: float, standing: float, seg, params) -> dict[str, float]:
    """A store's draw on a segment, in logs, term by term."""
    doubt = 0.0
    if float(seg["accept_earned"]) >= 0.3:    # too cheap to be good
        doubt = -params["cheap_doubt"] * max(0.0, 0.85 - price) * (1 - standing)
    return {"worth": float(seg["worth_pull"]) * standing,
            "price": -float(seg["price_pull"]) * math.log(max(price, 0.05)),
            "over_price": math.log(max(keep(price, standing, seg, params), 1e-12)) + doubt}
