"""M8 - Conversion & order realisation.

The two-sided constraint is the spine of the whole simulation:

    orders = min(potential_demand, traffic_capacity, stock_capacity)

which makes under-marketing, wasted spend and stock-outs separately diagnosable
rather than collapsing them all into "your conversion rate was low".
"""
from __future__ import annotations

from .. import cod


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def run(world, params, resolved, ctx) -> None:
    orders: dict[str, float] = {}
    spare: dict[str, float] = {}

    for team in world.teams.values():
        tid = team.team_id
        cr = _conversion_rate(team, params, ctx)
        ctx.setdefault("conversion_rate", {})[tid] = cr

        # Returning visitors convert far better than cold traffic. Applying
        # one blended rate to both made retention self-defeating: the sessions
        # were sized at the higher rate in M6 and then converted at the lower
        # one here, so loyal customers delivered a fraction of the orders the
        # cohort ledger says they place.
        returning = ctx.get("sessions_returning", {}).get(tid, 0.0)
        cold = max(0.0, ctx["sessions"][tid] - returning)
        # Paid visitors from a well-aimed campaign convert better than a broad
        # one's, and a badly aimed one's worse. Exactly 1.0 with no campaigns.
        paid_mult = ctx.get("paid_cvr_mult", {}).get(tid, 1.0)
        if paid_mult != 1.0:
            paid_frac = ctx.get("paid_share_cold", {}).get(tid, 0.0)
            cold_cr = cr * (1 + paid_frac * (paid_mult - 1))
        else:
            cold_cr = cr
        ctx.setdefault("cold_cr", {})[tid] = cold_cr
        traffic_capacity = (cold * cold_cr
                            + returning * cr * params["repeat_cr_multiplier"])
        ctx.setdefault("traffic_capacity", {})[tid] = traffic_capacity
        stock_capacity = ctx.get("stock_capacity", {}).get(tid, float("inf"))
        potential = ctx["potential"][tid]

        realised = min(potential, traffic_capacity, stock_capacity)
        orders[tid] = realised
        # What this team could have sold had stock not bound - the honest
        # forecasting basis for M3. Potential alone carries the headroom that
        # traffic never converts, so forecasting on it over-orders by design.
        sellable = min(potential, traffic_capacity)
        ctx.setdefault("sellable", {})[tid] = sellable
        # Share of servable demand actually served. A stock-out does not show up
        # as an unfilled order - orders are capped at available stock - it shows
        # up as demand that never became an order at all.
        ctx.setdefault("service_level", {})[tid] = (
            realised / sellable if sellable > 0 else 1.0)
        spare[tid] = max(0.0, min(traffic_capacity, stock_capacity) - realised)

        # The diagnosis a debrief actually needs: which of the three actually
        # bound, not which was checked first.
        limits = {
            "under_marketing": traffic_capacity,
            "stock_out": stock_capacity,
            "wasted_spend": potential,
        }
        binding = min(limits, key=limits.get)
        spread = (max(limits.values()) - min(limits.values())) / max(limits.values(), default=1)
        if spread < 0.05:
            binding = "balanced"
        ctx.setdefault("binding_constraint", {})[tid] = binding

    # Orders before and after unmet demand is offered round again, for the
    # instructor's allocation workbook (ecomsim.allocation).
    ctx["orders_own"] = dict(orders)
    _redistribute(world, params, ctx, orders, spare)
    ctx["orders_reoffered"] = dict(orders)
    from .. import marketplace
    marketplace.take_orders(world, params, ctx, orders)
    if ctx.get("cod_rules"):
        cod.switch_off(world, params, ctx, orders)
        cod.set_refusals(world, params, ctx, orders)
        cod.screen(world, params, ctx, orders)
    ctx["orders"] = orders
    # Marketplace sessions and demand join the totals now, so conversion, the
    # forecast basis and the service level cover every order the team sold.
    for tid, extra in ctx.get("mp_sessions", {}).items():
        ctx["sessions"][tid] += extra
        ctx["sessions_split"][tid]["marketplace"] = extra
        wanted = ctx.get("mp_demand", {}).get(tid, 0.0)
        ctx["sellable"][tid] += wanted
        ctx["service_level"][tid] = (orders[tid] / ctx["sellable"][tid]
                                     if ctx["sellable"][tid] > 0 else 1.0)


def _conversion_rate(team, params, ctx) -> float:
    tid = team.team_id
    price_index = ctx.get("price_index", {}).get(tid, 1.0)
    instock = ctx.get("instock_ratio", {}).get(tid, 0.95)
    gateway = ctx.get("gateway_success", {}).get(tid, 0.91)
    cod_on = ctx.get("cod_enabled", {}).get(tid, True)
    fit = ctx.get("assortment_fit_mean", {}).get(tid, 0.5)

    # The old floor of 0.5 meant a price beyond ~1.5x the market cost nothing
    # more in conversion, which made pricing high a dominant strategy. Under
    # like-for-like pricing the response keeps working all the way up.
    if ctx.get("fair_pricing"):
        m_price = _clamp(price_index ** params["price_elasticity_fair"], 0.05, 1.8)
    else:
        m_price = _clamp(price_index ** params["price_elasticity"], 0.5, 1.8)
    # Shoppers a price well above the rest of the market turns away (M7).
    m_price *= ctx.get("price_keep", {}).get(tid, 1.0)
    m_memory = 1.0
    if ctx.get("positioning"):
        # The same judgement of worth and price that shared the orders (M7),
        # not a second penalty: orders are the lesser of demand and visitors
        # converted, so a strong offer needs to turn more visitors into buyers.
        from .. import positioning
        near = ctx.get("price_vs_market", {}).get(tid, {})
        cheap = min(1.0, sum(near.values()) / len(near)) if near else 1.0
        # What customers notice of the price only over time is left out here and
        # comes back as the share of them kept (price memory).
        seen, m_memory = positioning.felt(ctx, tid)
        pull = positioning.offer_pull({c: p * seen for c, p in near.items()},
                                      team.market_standing, params)
        m_price = _clamp(pull ** params["offer_conversion"], 0.3,
                         params["offer_conversion_cap"])
        # On top, a low price turns visitors into buyers whatever the brand: an
        # unknown name reduces the gain and cannot cancel it.
        m_price *= max(cheap, 0.5) ** -params["low_price_lift"]
    m_ux = _clamp(1 + params["ux_cr_coef"] * (team.ux_score - 0.5), 0.75, 1.25)
    # Prior round's rating: ratings never affect the round in which they are earned.
    m_rating = _clamp(1 + params["rating_cr_coef"] * (team.rating - 4.0), 0.70, 1.20)
    m_stock = _clamp(1 - params["stockout_cr_penalty"] * (1 - instock), 0.55, 1.0)
    m_pay = gateway * (1 + params["cod_cr_lift"] * (1.0 if cod_on else 0.0))
    if ctx.get("cod_rules"):
        m_pay = cod.payment_factor(
            params, gateway, float(ctx["resolved"][tid].get("9.2", 0) or 0))
    m_deliv = _clamp(1 + params["deliv_cr_coef"] * (team.delivery_perceived - 0.5), 0.85, 1.20)
    m_assort = _clamp(1 + params["assort_cr_coef"] * (fit - 0.5), 0.90, 1.12)
    from .m09_basket import freeship_conversion
    threshold = ctx.get("resolved", {}).get(tid, {}).get("2.4")
    m_ship = freeship_conversion(float(threshold), params) if threshold not in (None, "") else 1.0
    if tid in ctx.get("delivery_terms", {}):
        m_ship = 1.0          # the fee is already in the price shoppers compare (delivery.py)

    ctx.setdefault("cr_parts", {})[tid] = {
        "base": params["cr_base"], "price": m_price, "website": m_ux, "rating": m_rating,
        "stock": m_stock, "payment": m_pay, "delivery": m_deliv, "range": m_assort,
        "free_delivery": m_ship, "price_memory": m_memory, "ux_score": team.ux_score, "rating_value": team.rating}
    return (params["cr_base"] * m_price * m_ux * m_rating
            * m_stock * m_pay * m_deliv * m_assort * m_ship * m_memory)


def _reoffer_by_choice(world, params, ctx, orders, spare) -> None:
    """Shoppers a store could not serve choose again, by the same rules.

    Each segment's unserved shoppers go to the other sellers in proportion to
    what those won of that segment, the AI rivals included. So a store its
    segment had already refused is not handed the customers a rival ran out for.
    """
    detail = ctx["share_detail"]
    won, pools = detail["won"], detail["pools"]
    share = {t: {s: (v / pools[s] if pools.get(s) else 0.0) for s, v in segs.items()}
             for t, segs in won.items()}
    unmet = {t: max(0.0, ctx["potential"][t] - orders[t]) for t in orders}
    for _ in range(int(params["redistribution_iterations"])):
        gained = dict.fromkeys(orders, 0.0)
        for source, lost in unmet.items():
            if lost <= 1e-6:
                continue
            total = sum(won[source].values()) or 1.0
            for seg, v in won[source].items():
                open_to = {t: share[t].get(seg, 0.0) for t in share
                           if t != source and (t not in orders or spare[t] > 1e-6)}
                field = sum(open_to.values())
                if field <= 0:
                    continue
                for t, s in open_to.items():
                    if t in orders:
                        gained[t] += lost * v / total * s / field
        left = {}
        for t, g in gained.items():
            take = min(g, spare[t])
            orders[t] += take
            spare[t] -= take
            left[t] = g - take          # full now: these try once more
        unmet = left


def _redistribute(world, params, ctx, orders, spare) -> None:
    """Two passes, then residual demand leaks out of the category.

    Not iterated to convergence: real markets lose customers who do not buy at
    all, and unbounded iteration hides the consequence of a stock-out.
    """
    if ctx.get("positioning"):
        _reoffer_by_choice(world, params, ctx, orders, spare)
        return
    for _ in range(int(params["redistribution_iterations"])):
        unmet = sum(max(0.0, ctx["potential"][t] - orders[t]) for t in orders)
        if unmet <= 1e-6:
            return
        capacity = sum(spare.values())
        if capacity <= 1e-6:
            return
        for tid in orders:
            take = min(spare[tid], unmet * (spare[tid] / capacity))
            orders[tid] += take
            spare[tid] -= take
