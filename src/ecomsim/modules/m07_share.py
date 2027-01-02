"""M7 - Demand & share allocation.

Logit attractiveness over hidden segment weights. share_sensitivity above 4.5
produces winner-take-all: a small Round 2 lead compounds to total share by
Round 6 and the rest of the class disengages (docs/04).
"""
from __future__ import annotations

import math

from .. import delivery, mix, positioning


def run(world, params, resolved, ctx) -> None:
    beta = params["share_sensitivity"]

    # N<=3 is a tug-of-war under a plain logit; damp it and add incumbents.
    if len(world.teams) <= 3:
        beta = min(beta, 1.4)
    elif len(world.teams) >= 12:
        beta = max(beta, 2.6)

    category_orders = world.category_size / max(world.market_avg_aov, 1.0)

    utilities: dict[str, dict[str, float]] = {}
    for team in world.teams.values():
        utilities[team.team_id] = {
            seg["code"]: _utility(team, seg, params, ctx) for seg in params.segments
        }
    for inc in world.incumbents:
        utilities[inc["id"]] = {
            seg["code"]: inc["utility"] for seg in params.segments
        }

    rules = bool(ctx.get("positioning"))
    if rules:
        positioning.update(world, params, ctx)
        positioning.judge_prices(world, params, ctx)
        delivery.set_terms(world, params, ctx)
        standings = ({t: x.market_standing for t, x in world.teams.items()}
                     | {i["id"]: positioning.RIVALS.get(i["id"], (1.0, 0.4))[1]
                        for i in world.incumbents})
    scored: dict[str, dict[str, dict]] = {}      # store -> segment -> its draw, by term

    potential: dict[str, float] = {tid: 0.0 for tid in utilities}
    # Who the contested demand came from, not just how much of it there was.
    # A customer won from Quality Loyalists repeats half again as often as one
    # won from Deal Hunters, and M12 cannot know that unless M7 says so.
    by_segment: dict[str, dict[str, float]] = {tid: {} for tid in utilities}
    focus: dict[str, dict[str, float]] = {tid: {} for tid in utilities}
    pools: dict[str, float] = {}
    # Category pools: shoppers come for a category, so each category is its
    # own pool and a store competes only in the categories it sells, pulled in
    # proportion to how much of that category's range it carries. Without
    # them the whole market is one pool, whatever a store sells.
    categories = (category_weights(params) if ctx.get("category_pools")
                  else {"": (1.0, {})})
    category_won: dict[str, dict[str, float]] = {tid: {} for tid in utilities}
    category_pool_orders: dict[str, float] = {}
    if ctx.get("category_pools"):
        # The market's rupees buy standard-size baskets; a category whose
        # orders hold more items makes fewer orders of them. Sizing it this
        # way keeps one category's basket from changing another's orders.
        category_orders *= (getattr(world, "market_avg_basket", 1.0)
                            * orders_per_standard_basket(params))
    # Shoppers a store would draw, and those its prices do not turn away.
    drawn = {tid: 0.0 for tid in world.teams}
    kept = {tid: 0.0 for tid in world.teams}
    for cat, (cat_share, cat_skus) in categories.items():
        presence = {tid: (_presence(world.teams.get(tid), cat_skus, params)
                          if cat else 1.0) for tid in utilities}
        category_pool_orders[cat] = category_orders * cat_share
        gaps = (_price_gaps(world, cat_skus, params, ctx) if cat and not rules else {})
        ratios = positioning.price_ratios(world, cat_skus, params, ctx) if rules else {}
        for tid in world.teams:
            if tid in ratios:
                ctx.setdefault("price_vs_market", {}).setdefault(tid, {})[cat] = ratios[tid]
        if "inc_a" in ratios and ctx.get("engine_repairs"):
            # EV-02: a rival cuts its price, so more price-led shoppers go to it.
            # It is left out of the market price the teams are judged against: a
            # store that did nothing must not be called overpriced for a year.
            ratios["inc_a"] *= ctx.get("events", {}).get("incumbent_price_mult", 1.0)
        for seg in params.segments:
            code, seg_share = seg["code"], float(seg["share"])
            for tid in utilities:
                focus[tid][code] = _team_focus(world, tid, seg, params, ctx)
            if rules:
                exps = _draws(world, utilities, ratios, standings, seg, cat_share, scored,
                              beta, params, ctx)
                exps = {t: e * focus[t][code] * presence[t] for t, e in exps.items()}
            else:
                exps = {tid: math.exp(beta * u[code]) * focus[tid][code] * presence[tid]
                        for tid, u in utilities.items()}
            seg_orders = category_orders * seg_share * cat_share
            if cat and not rules:
                before = sum(exps.values()) or 1.0
                for tid in world.teams:
                    keep = price_keep(gaps.get(tid, 0.0), seg, params)
                    would = seg_orders * exps[tid] / before
                    drawn[tid] += would
                    kept[tid] += would * keep
                    exps[tid] *= keep
            total = sum(exps.values()) or 1.0
            pools[code] = pools.get(code, 0.0) + seg_orders
            for tid, e in exps.items():
                won = seg_orders * (e / total)
                potential[tid] += won
                by_segment[tid][code] = by_segment[tid].get(code, 0.0) + won
                if cat:
                    category_won[tid][cat] = category_won[tid].get(cat, 0.0) + won
    if ctx.get("category_pools"):
        ctx["category_won"] = category_won
        # Read by repeat demand here, conversion (M8) and the marketplace.
        ctx["price_keep"] = {tid: (kept[tid] / drawn[tid] if drawn[tid] > 0 else 1.0)
                             for tid in world.teams}
    if rules:
        ctx["price_keep"] = {tid: _customers_kept(team, by_segment[tid], category_won[tid],
                                                  params, ctx)
                             for tid, team in world.teams.items()}
        for tid, segs in scored.items():
            utilities[tid] = {code: sum(t.values()) for code, t in segs.items()}

    # What the share was made of, for the instructor's allocation workbook
    # (ecomsim.allocation). Read only by reports: nothing below uses it.
    ctx["share_detail"] = {
        "category_size": world.category_size,
        "avg_order": world.market_avg_aov,
        "orders": category_orders,
        "beta": beta,
        "pools": pools,
        "category_pools": category_pool_orders if ctx.get("category_pools") else {},
        "category_won": category_won if ctx.get("category_pools") else {},
        "utility": utilities,
        "focus": focus,
        "won": by_segment,
        "inputs": {team.team_id: _inputs(team, params, ctx) for team in world.teams.values()},
        "parts": {team.team_id: (scored[team.team_id] if rules else
                                 {seg["code"]: utility_parts(team, seg, params, ctx)
                                  for seg in params.segments})
                  for team in world.teams.values()},
    }

    for tid, won in by_segment.items():
        drawn = sum(won.values()) or 1.0
        ctx.setdefault("segment_mix", {})[tid] = {
            code: value / drawn for code, value in won.items()}

    # Repeat demand sits on top of the contested pool.
    for team in world.teams.values():
        repeat = _repeat_demand(team, params, ctx)
        repeat *= ctx.get("price_keep", {}).get(team.team_id, 1.0)
        potential[team.team_id] += repeat
        ctx.setdefault("repeat_demand", {})[team.team_id] = repeat
        if ctx.get("category_pools"):
            team.basket_factor = mix.basket_factor(team, params, ctx)
            # Without the shopper budget: what M9 sizes the market on, so the
            # ranges stores choose do not change the rupees shoppers spend.
            ctx.setdefault("market_basket", {})[team.team_id] = mix.basket_factor(
                team, params, ctx, budget=0.0)

    ctx["potential"] = potential


def _draws(world, utilities, ratios, standings, seg, cat_share, scored, beta, params, ctx):
    """Every seller's draw on one segment in one category (positioning.py).

    Worth and price as the segment weighs them, then stock and range as the
    share model has always weighed them. `scored` collects each store's terms,
    averaged over the categories, in the units of _utility.
    """
    out = {}
    ai = {i["id"]: i["utility"] for i in world.incumbents}
    for tid in utilities:
        if tid not in ratios:
            out[tid] = 0.0
            continue
        seen, kept = positioning.felt(ctx, tid)
        t = positioning.terms(ratios[tid] * seen, standings[tid], seg, params)
        t["over_price"] += math.log(kept)
        if tid in ai:
            out[tid] = math.exp(sum(t.values()) + beta * (ai[tid] - params["incumbent_a_utility"]))
            continue
        x = _inputs(world.teams[tid], params, ctx)
        instock = float(seg["w_availability"]) * (x["instock"] - 0.95)
        fit = float(seg["w_fit"]) * (x["fit"].get(seg["code"], 0.5) - 0.5)
        out[tid] = math.exp(sum(t.values()) + beta * (instock + fit))
        terms = scored.setdefault(tid, {}).setdefault(seg["code"], dict.fromkeys(
            ("price", "over_price", "quality", "delivery", "instock", "brand", "fit"), 0.0))
        for key, v in (("price", t["price"] / beta), ("over_price", t["over_price"] / beta),
                       ("quality", t["worth"] / beta), ("instock", instock), ("fit", fit)):
            terms[key] += cat_share * v
    return out


def _customers_kept(team, won, by_category, params, ctx) -> float:
    """Share of a store's own customers who still accept its price, by the
    segments they came from - so a price rise costs it repeat orders too."""
    mix_now = {s: v / (sum(won.values()) or 1.0) for s, v in won.items()}
    held = getattr(team, "customer_mix", None) or {
        str(s["code"]): float(s["share"]) for s in params.segments}
    prices = ctx.get("price_vs_market", {}).get(team.team_id, {})
    total = sum(by_category.get(c, 0.0) for c in prices)
    price = (sum(p * by_category.get(c, 0.0) for c, p in prices.items()) / total if total
             else max(prices.values(), default=1.0))
    seen, kept = positioning.felt(ctx, team.team_id)
    out = kept * sum(held.get(s["code"], 0.0) * positioning.keep(
        price * seen, team.market_standing, s, params) for s in params.segments)
    if sum(won.values()) > 0:
        team.customer_mix = {s: 0.5 * held.get(s, 0.0) + 0.5 * v for s, v in mix_now.items()}
    return out


def category_weights(params) -> dict[str, tuple[float, dict[str, float]]]:
    """Each category's share of the market's orders, and its products' weights.

    Markets are sized in rupees (mix.market_units); a category whose orders
    hold more items reaches the same rupees with fewer orders.
    """
    markets, basket = mix.market_units(params), mix.category_basket(params)
    orders = {cat: sum(w.values()) / basket[cat] for cat, w in markets.items()}
    total = sum(orders.values()) or 1.0
    return {cat: (orders[cat] / total, markets[cat]) for cat in markets}


def orders_per_standard_basket(params) -> float:
    """Orders the whole market makes per units_per_order items it buys."""
    markets, basket = mix.market_units(params), mix.category_basket(params)
    units = {cat: sum(w.values()) for cat, w in markets.items()}
    return sum(units[c] / basket[c] for c in units) / (sum(units.values()) or 1.0)


def _price_gaps(world, cat_skus: dict[str, float], params, ctx) -> dict[str, float]:
    """How far each store's net prices in a category sit above the rest of
    the market's, as a ratio (0.2 = 20% dearer; 0 at or below it).

    Like for like: each product after its discount against its catalogue
    price. The rest of the market is every other store selling the category
    and the incumbents, who sell at the catalogue price.
    """
    rel = {}
    for tid, team in world.teams.items():
        sold = [c for c in mix.active(team, params) if c in cat_skus]
        if not sold:
            continue
        d = ctx["resolved"][tid]
        w = sum(cat_skus[c] for c in sold) or 1.0
        rel[tid] = sum(cat_skus[c] * mix.unit_net_price(team, params, d, c)
                       / float(params.sku(c)["list_price"]) for c in sold) / w
    n_inc, total = len(world.incumbents), sum(rel.values())
    out = {}
    for tid, r in rel.items():
        others = len(rel) - 1 + n_inc
        rest = (total - r + n_inc) / others if others > 0 else 1.0
        out[tid] = max(0.0, r / max(rest, 1e-6) - 1)
    return out


def price_keep(gap: float, seg, params) -> float:
    """Share of a segment's shoppers who stay when a store is `gap` dearer.

    Personal care and homecare are price-sensitive: each extra point above the
    market turns away more shoppers than the last. Segments that pay more
    (wtp_index above 1) start to leave later. This is on top of the ordinary
    response to price in _utility and M8.
    """
    slack = 1 + params["price_drop_tolerance"] * max(0.0, float(seg["wtp_index"]) - 1)
    over = max(0.0, (1 + gap) / slack - 1)
    return math.exp(-params["price_drop_curve"] * over ** 2)


def _presence(team, cat_skus: dict[str, float], params) -> float:
    """How strongly a store competes in a category: 0 if it sells none of it.

    Incumbents (team None) are established in every category. A store pulls
    in proportion to the share of the category's range it carries, raised to
    category_depth_exponent: one product of five competes, but less than the
    full line.
    """
    if team is None:
        return 1.0
    carried = set(team.active_skus or [s["code"] for s in params.skus])
    full = sum(cat_skus.values())
    have = sum(w for code, w in cat_skus.items() if code in carried)
    if have <= 0 or full <= 0:
        return 0.0
    return (have / full) ** params["category_depth_exponent"]


def _team_focus(world, tid: str, seg, params, ctx) -> float:
    """Incumbents have no founding round, so they carry no focus."""
    team = world.teams.get(tid)
    return _focus_weight(team, seg, params, ctx) if team is not None else 1.0


def _repeat_demand(team, params, ctx) -> float:
    """Orders the installed base will place, from the cohort ledger."""
    uplift = ((1 + 0.45 * ctx.get("retention_effect", {}).get(team.team_id, 0.0))
              * ctx.get("repeat_mult", {}).get(team.team_id, 1.0))
    from .. import marketplace
    return sum(
        c.active * c.freq * params["cohort_freq_scale"] * uplift
        for c in team.cohorts
        if not marketplace.is_marketplace(c)    # they buy through the marketplace (M8)
    )


def _utility(team, seg, params, ctx) -> float:
    price_index = ctx.get("price_index", {}).get(team.team_id, 1.0)
    price_index = max(params["price_index_floor"],
                      min(params["price_index_cap"], price_index))
    instock = ctx.get("instock_ratio", {}).get(team.team_id, 0.95)
    fit = ctx.get("assortment_fit", {}).get(team.team_id, {}).get(seg["code"], 0.5)

    # Like-for-like games: past what a segment will pay, it walks. Quality
    # Loyalists (1.25) shrug at a price Value Seekers (0.85) will not touch,
    # which is what makes premium a positioning rather than a free margin.
    over_wtp = 0.0
    if ctx.get("fair_pricing"):
        over_wtp = params["wtp_penalty"] * max(0.0, price_index - float(seg["wtp_index"]))

    return (
        float(seg["w_price"]) * (1 - price_index) - over_wtp
        + float(seg["w_quality"]) * team.quality_perceived
        + float(seg["w_delivery"]) * team.delivery_perceived
        + float(seg["w_availability"]) * instock
        + float(seg["w_brand"]) * team.brand_equity
        + float(seg["w_fit"]) * fit
    )


def _inputs(team, params, ctx) -> dict:
    """The six scores M7 read for a team, as it read them."""
    tid = team.team_id
    price_index = ctx.get("price_index", {}).get(tid, 1.0)
    return {
        "price_index": max(params["price_index_floor"],
                           min(params["price_index_cap"], price_index)),
        "quality": team.quality_perceived,
        "delivery": team.delivery_perceived,
        "instock": ctx.get("instock_ratio", {}).get(tid, 0.95),
        "brand": team.brand_equity,
        "fit": dict(ctx.get("assortment_fit", {}).get(tid, {})),
    }


def utility_parts(team, seg, params, ctx) -> dict:
    """_utility, term by term: weight x score for each of the six scores, and
    the over-price penalty (negative). The terms add up to _utility."""
    x = _inputs(team, params, ctx)
    over_wtp = 0.0
    if ctx.get("fair_pricing"):
        over_wtp = params["wtp_penalty"] * max(0.0, x["price_index"] - float(seg["wtp_index"]))
    return {
        "price": float(seg["w_price"]) * (1 - x["price_index"]),
        "over_price": -over_wtp,
        "quality": float(seg["w_quality"]) * x["quality"],
        "delivery": float(seg["w_delivery"]) * x["delivery"],
        "instock": float(seg["w_availability"]) * x["instock"],
        "brand": float(seg["w_brand"]) * x["brand"],
        "fit": float(seg["w_fit"]) * x["fit"].get(seg["code"], 0.5),
    }


def _focus_weight(team, seg, params, ctx) -> float:
    """What the team said it was going after, in Round 0 (D0.3).

    Focus is not extra merit, so it does not belong in the utility - a team
    does not become a better proposition by announcing a target. It is where
    the business points itself: who the creative talks to, which keywords it
    buys, what the shelf looks like. So it multiplies the draw from a segment
    rather than the attractiveness within it, and its size does not depend on
    how sharp the share model happens to be tuned.

    Inside a chosen segment the tilt is scaled by how well the business
    actually fits it, so declaring Premium/Gifting while pricing at value tier
    turns the focus against you. Outside the chosen segments it is always a
    cost: aiming at two groups means showing up less for the other three.

    A going-concern game has no founding record, so there is no focus and
    nothing here changes.
    """
    chosen = list(getattr(getattr(team, "founding", None),
                          "segment_priority", None) or [])
    if not chosen:
        return 1.0

    coef = params["segment_focus_coef"]
    if seg["code"] in chosen:
        fit = ctx.get("assortment_fit", {}).get(
            team.team_id, {}).get(seg["code"], 0.5)
        # fit runs 0..1 and sits at 0.5 for an indifferent match, so a
        # well-fitted focus earns the tilt and a contradictory one pays it.
        return max(0.1, 1 + coef * (2 * fit - 1))
    return max(0.1, 1 - coef * params["segment_focus_spill"])
