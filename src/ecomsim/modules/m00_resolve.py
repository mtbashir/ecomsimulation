"""M0 - Resolve decisions.

The engine never reads a decision directly. It reads a resolved value - the
team's input if enabled and unlocked, otherwise the configured default. This
single indirection is what makes presets work (docs/04).

This module also derives the cross-team quantities every later module needs:
price index is relative, so it cannot be computed one team at a time.
"""
from __future__ import annotations

from .. import assortment, cod

TIER_SCORE = {"economy": 0.38, "standard": 0.62, "premium": 0.88}
PACKAGING_SCORE = {"basic": 0.25, "branded": 0.55, "premium": 0.85}
GATEWAY_SUCCESS = {"A": 0.91, "B": 0.84, "C": 0.96}
RETURN_POLICY_KEY = {
    "free": "policy_mult_free_returns",
    "customer_pays": "policy_mult_customer_pays",
    "restocking": "policy_mult_restocking",
}


DISCRETIONARY = ("3.1", "3.2", "3.3", "3.4", "3.5", "3.7", "3.8", "3.9",
                 "5.1", "6.1", "7.4")
CAPEX = ("11.1", "11.2", "11.3", "11.4", "11.5")


def _administration(team, d) -> None:
    """Halve discretionary spend, block new capex and research.

    Capping at the prior round is no constraint on a team that blew up while
    spending 3x - it just keeps buying growth on the administrator's money.
    """
    if team.in_administration:
        for k in DISCRETIONARY:
            cap = 0.5 * team.last_discretionary.get(k, 0.0)
            d[k] = min(float(d.get(k, 0) or 0), cap)
        for k in CAPEX:
            d[k] = False
        d["12.1"] = []
    team.last_discretionary = {k: float(d.get(k, 0) or 0) for k in DISCRETIONARY}


def run(world, params, resolved, ctx) -> None:
    net_prices: dict[str, float] = {}
    ref_prices: dict[str, float] = {}
    ctx["engine_repairs"] = bool(getattr(world, "engine_repairs", False))
    ctx["cod_rules"] = cod.active(world)
    ctx["fair_pricing"] = bool(getattr(world, "fair_pricing", False))
    ctx["category_pools"] = bool(getattr(world, "category_pools", False))
    ctx["positioning"] = ctx["category_pools"] and bool(
        getattr(world, "positioning_rules", False))
    for team in world.teams.values():
        from .. import mix
        team.shopper_budget = params["shopper_budget"] if ctx["positioning"] else 0.0
        if not ctx["category_pools"]:
            team.basket_factor = None
        elif getattr(team, "basket_factor", None) is None:
            team.basket_factor = mix.range_basket_factor(
                mix.active(team, params), params, team.shopper_budget)

    for team in world.teams.values():
        tid = team.team_id
        d = ctx["resolved"][tid]
        # The range first: price, breadth and demand all read it.
        assortment.start_of_month(team, world, params, ctx, d)
        _administration(team, d)

        discount = _clamp(_discount(team, params, d), 0.0, 0.50)
        ctx.setdefault("discount", {})[tid] = discount

        list_price = _basket_list_price(team, params, d)
        ctx.setdefault("basket_list_price", {})[tid] = list_price
        net_prices[tid] = list_price * (1 - discount)
        ref_prices[tid] = _basket_reference_price(team, params)

        ctx.setdefault("quality_tier", {})[tid] = _quality_tier(team, params, d)
        ctx.setdefault("qa_score", {})[tid] = _spend_score(
            float(d.get("7.4", 0) or 0), 250_000
        )
        ctx.setdefault("gateway_success", {})[tid] = GATEWAY_SUCCESS.get(
            str(d.get("9.3", "A")), 0.91
        )
        cod_on = str(d.get("9.1", "on")) != "off"
        ctx.setdefault("cod_enabled", {})[tid] = cod_on
        incentive = float(d.get("9.2", 0) or 0)
        cod_est = cod.share(params, cod_on, incentive, ctx["cod_rules"])
        ctx.setdefault("prepaid_incentive_effect", {})[tid] = incentive * (1 - cod_est)
        ctx.setdefault("packaging", {})[tid] = PACKAGING_SCORE.get(
            str(d.get("8.5", "basic")), 0.25
        )
        ctx.setdefault("return_policy_mult", {})[tid] = params[
            RETURN_POLICY_KEY.get(str(d.get("10.4", "customer_pays")),
                                  "policy_mult_customer_pays")
        ]
        ctx.setdefault("retention_effect", {})[tid] = min(
            1.0, (float(d.get("6.1", 0) or 0) / 400_000) ** 0.5
        )
        _assortment_fit(team, params, ctx)

        if ctx["engine_repairs"] and d.get("12.1"):
            from .m16_research import WITHDRAWN_STUDIES
            d["12.1"] = [c for c in d["12.1"] if c not in WITHDRAWN_STUDIES]

        # What the team committed to spend on research this round. M16 cannot
        # do this: it runs after M14, so a cost it computed there was written
        # into ctx after the P&L had already read it, and research was free.
        ctx.setdefault("research_cost", {})[tid] = sum(
            float(params.study(code)["price"])
            for code in (d.get("12.1") or [])
            if any(st["code"] == code for st in params.studies)
        )
        # Spending fitted to cash plus the approved loan - or what is left on
        # the automatic line - before anything reads it (ecomsim.loans).
        from .. import loans
        loans.fund(team, world, params, d, ctx)
        if getattr(world, "positioning_rules", False):
            from .. import operating
            operating.start_month(team, params, d, ctx)

    # Price index is relative, so it needs every team's price first. Incumbents
    # sit in the average too - they are part of the market a team is priced against.
    incumbent_price = world.market_avg_price
    all_prices = list(net_prices.values()) + [incumbent_price] * len(world.incumbents)
    market_avg = sum(all_prices) / max(len(all_prices), 1)
    world.market_avg_price = market_avg

    for tid, price in net_prices.items():
        ctx.setdefault("net_unit_price", {})[tid] = price
        ctx.setdefault("price_index", {})[tid] = price / max(market_avg, 1.0)

    if getattr(world, "fair_pricing", False):
        # Like for like: each team's shelf against the same products at the
        # catalogue's mainstream price, then against the market's average of
        # that ratio. A shelf of Rs 600 dish liquid is not "cheap" next to a
        # shelf of Rs 2,900 serum; it is cheap only if the dish liquid is
        # priced below what dish liquid sells for. Incumbents price at the
        # catalogue, a ratio of 1.0.
        rel = {tid: net_prices[tid] / max(ref_prices[tid], 1.0) for tid in net_prices}
        rels = list(rel.values()) + [1.0] * len(world.incumbents)
        avg_rel = sum(rels) / max(len(rels), 1)
        for tid, r in rel.items():
            ctx["price_index"][tid] = r / max(avg_rel, 1e-6)


def monthly_discounts(d) -> dict:
    """Discount the team set on each product this month."""
    grid = d.get("1.1")
    if not isinstance(grid, dict):
        return {}
    return {code: float(cell["discount"]) for code, cell in grid.items()
            if isinstance(cell, dict) and cell.get("discount") is not None}


def _discount(team, params, d) -> float:
    """The discount the business is actually running.

    Discounting is set per product, so the rate that matters is the average
    across what sells - weighted by each line's share of volume, not a simple
    mean, because a deep cut on a line nobody buys is not a promotion. A team
    that has set nothing per product falls back to the single site-wide lever,
    which is what the file runner and the archetypes use.
    """
    per_product = monthly_discounts(d)
    if not per_product:
        return float(d.get("2.2", 0) or 0)
    skus = [params.sku(c) for c in team.active_skus] or params.skus
    total_w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    site_wide = float(d.get("2.2", 0) or 0)
    return sum(per_product.get(s["code"], site_wide) * float(s["revenue_weight"])
               for s in skus) / total_w


def monthly_prices(d) -> dict:
    """Prices the team set for this month, keyed by product."""
    grid = d.get("1.1")
    if not isinstance(grid, dict):
        return {}
    return {code: float(cell["price"]) for code, cell in grid.items()
            if isinstance(cell, dict) and cell.get("price")}


def monthly_sourcing(d) -> dict:
    """Where the team is sourcing each product from this month."""
    grid = d.get("1.1")
    if not isinstance(grid, dict):
        return {}
    return {code: str(cell["sourcing"]) for code, cell in grid.items()
            if isinstance(cell, dict) and cell.get("sourcing")}


def _basket_list_price(team, params, d=None) -> float:
    """Revenue-weighted average unit price across the team's active SKUs.

    A team that priced its own catalogue in Round 0 is charged what it set -
    the tier multiplier is not applied on top, because the team has already
    taken the pricing decision. Positioning still costs and still shows up in
    perception; it just no longer prices the shelf for you.

    Anything the team never priced falls back to the catalogue reference at its
    positioning tier, which is what a going-concern game uses throughout.
    """
    skus = [params.sku(c) for c in team.active_skus] or params.skus
    total_w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    # This month's price list wins over the founding one, which wins over the
    # catalogue at the team's tier. Re-pricing is a monthly decision; not
    # taking it leaves last month's shelf exactly as it was.
    this_month = monthly_prices(d or {})
    founding = team.sku_prices or {}
    base = sum(
        this_month.get(s["code"],
                       founding.get(s["code"],
                                    float(s["list_price"]) * team.price_multiplier))
        * float(s["revenue_weight"])
        for s in skus
    ) / total_w
    return base


def _basket_reference_price(team, params) -> float:
    """The team's own shelf at catalogue (mainstream) prices, weighted as
    `_basket_list_price` weights it - the like-for-like yardstick."""
    skus = [params.sku(c) for c in team.active_skus] or params.skus
    total_w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    return sum(float(s["list_price"]) * float(s["revenue_weight"])
               for s in skus) / total_w


def _quality_tier(team, params, d) -> float:
    """Actual quality is set by what the team sources, not what it says."""
    override = d.get("1.5")
    if isinstance(override, str) and override in TIER_SCORE:
        return TIER_SCORE[override]
    skus = [params.sku(c) for c in team.active_skus] or params.skus
    total_w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    return sum(
        TIER_SCORE[str(s["tier"])] * float(s["revenue_weight"]) for s in skus
    ) / total_w


def _assortment_fit(team, params, ctx) -> None:
    """How well the active catalogue matches each segment's needs.

    Breadth helps everyone a little; tier alignment is what actually separates
    Premium/Gifting from Value Seekers.
    """
    tid = team.team_id
    breadth = len(team.active_skus) / max(len(params.skus), 1)
    tier = ctx["quality_tier"][tid]
    fits = {}
    for seg in params.segments:
        wtp = float(seg["wtp_index"])
        alignment = 1.0 - abs(tier - _clamp((wtp - 0.6) / 1.1, 0.0, 1.0))
        fits[seg["code"]] = _clamp(0.35 * breadth + 0.65 * alignment, 0.0, 1.0)
    ctx.setdefault("assortment_fit", {})[tid] = fits
    ctx.setdefault("assortment_fit_mean", {})[tid] = sum(fits.values()) / len(fits)


def _spend_score(spend: float, reference: float) -> float:
    """Diminishing-returns score in [0,1] for a discretionary spend line."""
    return min(1.0, (spend / reference) ** 0.5) if spend > 0 else 0.0


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))
