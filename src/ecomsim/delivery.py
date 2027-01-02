"""What shoppers pay for delivery, and what the free-delivery bar does.

Consumer-goods market rules (docs/03, mechanism 12), in games on the positioning
rules. An order under the store's bar (decision 2.4) pays a delivery fee, which
the store keeps. Shoppers count the fee as part of the price, so each segment
reacts to it as it does to price (positioning.price_ratios). Shoppers whose
basket is already near the bar add items to reach it.

The bar is judged against the store's own typical basket: PKR 3,000 is one more
item for a gift store and a second basket for one that sells soap. Before this
it was judged against one market-wide basket and the fee was never charged, so a
high bar was a free gain for every store.
"""
from __future__ import annotations

import math

MARKET_BAR = 2500.0          # the bar an ordinary seller sets, AI rivals included


def _share_under(bar: float, basket: float, params) -> float:
    """Share of orders below a bar. Baskets spread around the typical one
    (log-normal, mean = the typical basket)."""
    if bar <= 0 or basket <= 0:
        return 0.0
    s = params["basket_spread"]
    return 0.5 * (1 + math.erf((math.log(bar / basket) + s * s / 2) / s / math.sqrt(2)))


def terms(bar: float, basket: float, params) -> dict[str, float]:
    """One store's month: who tops up, who pays, and how dear that looks.

    lift: basket multiplier from items added to reach the bar; payers: share of
    orders that pay the fee; load: the fee per order as shoppers feel it, as a
    share of the basket.
    """
    bar = max(0.0, float(bar or 0.0))
    under = _share_under(bar, basket, params)
    near = under - _share_under(bar * (1 - params["topup_reach"]), basket, params)
    topped = params["topup_share"] * near
    added = topped * bar * params["topup_reach"] / 2        # the average gap to the bar
    payers = under - topped
    return {"basket": basket, "bar": bar, "lift": 1 + added / basket if basket > 0 else 1.0,
            "payers": payers,
            "load": params["delivery_fee_weight"] * payers * params["delivery_fee"] / max(basket, 1.0)}


def typical_basket(team, params, d) -> float:
    """The store's usual order at this month's prices, before packs or a bar."""
    from . import mix
    shares = mix.expected_shares(mix.active(team, params), params,
                                 bool(getattr(team, "basket_factor", None)),
                                 team.shopper_budget)
    return mix.units_per_order(team, params) * sum(
        w * mix.unit_net_price(team, params, d, c) for c, w in shares.items())


def set_terms(world, params, ctx) -> None:
    """Every store's delivery terms for the month, before orders are shared."""
    usual = 1 + terms(MARKET_BAR, params["aov_base"], params)["load"]
    for tid, team in world.teams.items():
        d = ctx["resolved"][tid]
        t = terms(d.get("2.4"), typical_basket(team, params, d), params)
        t["price_factor"] = (1 + t["load"]) / usual     # against an ordinary seller's terms
        ctx.setdefault("delivery_terms", {})[tid] = t


def income(ctx, tid: str, own_site_share: float, params) -> float:
    """Fees collected on the store's own-site parcels that were accepted. The
    marketplace sets its own delivery terms, and a refused parcel pays nothing."""
    t = ctx.get("delivery_terms", {}).get(tid)
    if not t:
        return 0.0
    accepted = ctx["orders"][tid] - ctx["rto_orders"][tid] - ctx["failed_orders"][tid]
    return max(0.0, accepted) * own_site_share * t["payers"] * params["delivery_fee"]
