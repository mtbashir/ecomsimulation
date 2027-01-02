"""Cash on delivery as it works in Pakistan (engine 2.17.0, docs/03).

In games on `world.cod_rules` most shoppers pay the courier at the door, and
customers refuse more parcels from stores they do not trust:

- Refusals. The store's customer rating sets its refusal rate, between 10% and
  20% of cash-on-delivery parcels. Dear baskets, slow couriers and late parcels
  raise it. An event may push it past the band, up to its own ceiling.
- Online payers refuse a few parcels too, and only they feel a payment gateway
  that fails.
- A store may check its cash-on-delivery orders before they ship: confirm them
  (9.4) or ask an advance on large ones (9.5). Checks stop parcels that would
  have been refused and lose a few good orders. Both happen before stock is
  taken, so M9 to M15 see only the orders shipped.
- A store that refuses cash on delivery loses three orders in four, taken last,
  after demand, visits and stock have set what it could sell.

The rating read here is last month's: nothing a month does to refusals feeds
back into the same month. Refusals do not lower the rating, because a customer
who never opened the parcel has nothing to review.
"""
from __future__ import annotations

import math

from . import delivery

CONFIRM, ADVANCE = "9.4", "9.5"
DECISIONS = (CONFIRM, ADVANCE)      # offered only in games on these rules
MP_FIELDS = ("mp_orders", "mp_new_orders", "mp_repeat_orders", "mp_demand")


def active(world) -> bool:
    """Whether this world runs on the rules. They read the parcel accounts of
    the engine 2.16.0 repairs, so they are never on without them."""
    return bool(getattr(world, "cod_rules", False)
                and getattr(world, "engine_repairs", False))


def share(params, cod_on: bool, discount: float, rules: bool) -> float:
    """Share of orders paid on delivery. The online discount moves buyers off it."""
    if not cod_on:
        return 0.0
    base, slope = ((params["cod_share_real"], params["cod_discount_shift"]) if rules
                   else (params["cod_share_base"], 2.4))
    return max(0.0, base - slope * discount)


def payment_factor(params, gateway: float, discount: float) -> float:
    """What the payment choices do to conversion. A failed online payment costs
    only the shoppers who pay online. Switching cash on delivery off is not
    counted here but in `switch_off`, where nothing can soften it."""
    s = share(params, True, discount, True)
    ref = params["gateway_reference"]
    return ref * (1 + params["cod_pay_lift"]) * ((1 - s) * gateway / ref + s)


def _by_rating(rating: float, weak: str, strong: str, params) -> float:
    """A straight line between two parameters over the rating, level at both ends."""
    lo, hi = params["refusal_rating_low"], params["refusal_rating_high"]
    x = max(0.0, min(1.0, (rating - lo) / (hi - lo)))
    return params[weak] + x * (params[strong] - params[weak])


def rating_rate(rating: float, params) -> float:
    """The refusal rate the rating alone gives."""
    return _by_rating(rating, "refusal_weak", "refusal_strong", params)


def banded(raw: float, rto_mult: float, params) -> tuple[float, float]:
    """A refusal rate held in the band, without and with the month's event. The
    event comes last, and is the one thing that may leave the band."""
    usual = max(params["refusal_floor"], min(params["refusal_ceiling"], raw))
    if rto_mult > 1:
        return usual, min(params["refusal_event_ceiling"], usual * rto_mult)
    return usual, usual


def refusal(rating: float, basket: float, days: float, sla: float, rto_mult: float,
            params) -> dict[str, float]:
    """The share of cash-on-delivery parcels refused this month, and its causes."""
    cap = params["refusal_basket_cap"]
    parts = {
        "rating": rating_rate(rating, params),
        "basket": max(1 - cap, min(1 + cap, (
            max(basket, 1.0) / params["refusal_basket_ref"]) ** params["refusal_basket_exp"])),
        "speed": 1 + params["refusal_day_coef"] * (days - params["refusal_days_ref"]),
        "late": 1 + params["rto_sla_coef"] * (1 - sla),
    }
    raw = parts["rating"] * parts["basket"] * parts["speed"] * parts["late"]
    usual, rate = banded(raw, rto_mult, params)
    return parts | {"raw": raw, "usual": usual, "event": rto_mult, "rate": rate}


def set_refusals(world, params, ctx, orders: dict[str, float]) -> None:
    """Every store's refusal rate for the month, on the orders it placed (M8)."""
    from .modules import m10_fulfilment as m10
    events = ctx.get("events", {})
    for tid, team in world.teams.items():
        d = ctx["resolved"][tid]
        bar = ctx.get("delivery_terms", {}).get(tid)
        basket = bar["basket"] if bar else delivery.typical_basket(team, params, d)
        days = sum(part * float(m10.courier(params, code)["avg_days"])
                   for code, part in m10.courier_mix(d).items())
        sla = m10.sla_attainment(team, params, d, orders[tid], events)
        ctx.setdefault("refusal", {})[tid] = refusal(
            team.rating, basket, days, sla, events.get("rto_mult", 1.0), params
        ) | {"sla": sla, "rating_value": team.rating, "typical_basket": basket, "days": days}


def switch_off(world, params, ctx, orders: dict[str, float]) -> None:
    """Stores that refuse cash on delivery lose three orders in four (M8).

    Called once every order is placed, own site and marketplace, so the cut is
    the same whichever of demand, visits or stock had set the number. The
    shoppers lost look once for a seller that still takes cash: the AI rivals
    and the other teams on the own site, other listed teams on the marketplace.
    A team takes what its visits and stock allow. The rest do not buy.
    """
    ctx["orders_before_cod"] = dict(orders)
    off = [t for t in orders if not ctx["cod_enabled"][t]]
    keep = {t: params["cod_off_kept"] * min(
        1.0, ctx["gateway_success"][t] / params["gateway_reference"]) for t in off}
    # What is left of the orders placed: the ledger and the forecast read it.
    ctx["ship_keep"] = {t: keep.get(t, 1.0) for t in orders}
    moves = ctx["cod_moves"] = {t: {"lost": 0.0, "to_teams": 0.0, "to_rivals": 0.0, "left": 0.0,
                                    "gained_own": 0.0, "gained_marketplace": 0.0} for t in orders}
    if not off:
        return

    listed = ctx.get("mp_orders", {})
    lost_own, lost_mp = {}, {}
    for t in off:
        gone = (1 - keep[t]) * orders[t]
        lost_mp[t] = (1 - keep[t]) * listed.get(t, 0.0)
        lost_own[t] = gone - lost_mp[t]
        moves[t]["lost"] = gone

    stock = {t: max(0.0, ctx.get("stock_capacity", {}).get(t, float("inf")) - orders[t])
             for t in orders if t not in keep}
    visits = {t: max(0.0, ctx["traffic_capacity"][t] - ctx["orders_reoffered"][t]) for t in stock}

    def hand_out(claims, room):
        """Give each taker its shoppers, all claims on it cut alike if it is short."""
        for t, by in claims.items():
            wanted = sum(by.values())
            fits = min(1.0, room[t] / wanted) if wanted > 0 else 0.0
            for source, n in by.items():
                moves[source]["to_teams"] += n * fits
            yield t, wanted * fits

    won, pools = ctx["share_detail"]["won"], ctx["share_detail"]["pools"]
    claims: dict[str, dict] = {}
    for source, lost in lost_own.items():
        drawn = sum(won[source].values())
        for seg, v in won[source].items():
            # By what each other seller won of the segment, as unserved demand is.
            open_to = {t: won[t].get(seg, 0.0) / pools[seg] if pools.get(seg) else 0.0
                       for t in won if t not in keep
                       and (t not in orders or min(stock[t], visits[t]) > 1e-6)}
            field = sum(open_to.values())
            if drawn <= 0 or field <= 0:
                continue
            for t, s in open_to.items():
                n = lost * v / drawn * s / field
                if t in orders:
                    claims.setdefault(t, {})[source] = claims.get(t, {}).get(source, 0.0) + n
                else:
                    moves[source]["to_rivals"] += n
    gained = {t: 0.0 for t in orders}
    for t, n in hand_out(claims, {t: min(stock[t], visits[t]) for t in stock}):
        gained[t] = n
        stock[t] -= n
        moves[t]["gained_own"] = n
        ctx["sellable"][t] += n

    claims = {}
    for source, lost in lost_mp.items():
        open_to = {t: listed[t] for t in listed if t not in keep and stock[t] > 1e-6}
        field = sum(open_to.values())
        for t, s in open_to.items():
            if field > 0 and lost > 0:
                claims.setdefault(t, {})[source] = lost * s / field
    for t, n in hand_out(claims, stock):
        gained[t] += n
        moves[t]["gained_marketplace"] = n
        for f in ("mp_orders", "mp_new_orders", "mp_demand"):
            ctx[f][t] += n

    for t in orders:
        if t in keep:
            orders[t] *= keep[t]
            ctx["sellable"][t] *= keep[t]
            for f in MP_FIELDS:
                if t in ctx.get(f, {}):
                    ctx[f][t] *= keep[t]
            m = moves[t]
            m["left"] = m["lost"] - m["to_teams"] - m["to_rivals"]
        else:
            orders[t] += gained[t]


def _large(basket: float, params) -> tuple[float, float]:
    """Orders above the advance bar: their share of orders and of order value,
    on the spread of baskets the free-delivery bar uses (delivery.py)."""
    bar, s = params["advance_bar"], params["basket_spread"]
    if basket <= 0:
        return 0.0, 0.0
    above = lambda shift: 0.5 * (1 - math.erf((math.log(bar / basket) + shift) / s / math.sqrt(2)))
    return above(s * s / 2), above(-s * s / 2)


def screen(world, params, ctx, orders: dict[str, float]) -> None:
    """Check cash-on-delivery orders before they ship (M8, decisions 9.4 and 9.5).

    A check stops parcels that would have been refused, some of which become
    sales the customer accepts, and loses a few good orders. What is left is
    what ships: orders, demand met and marketplace orders all shrink alike.
    """
    for tid, team in world.teams.items():
        d, ref, n = ctx["resolved"][tid], ctx["refusal"][tid], orders[tid]
        discount = float(d.get("9.2", 0) or 0)
        part = share(params, ctx["cod_enabled"][tid], discount, True)
        placed = n * part                      # cash-on-delivery orders placed
        how = str(d.get(CONFIRM) or "none")
        how = how if how in ("whatsapp", "calls") and placed > 0 else "none"
        advance = str(d.get(ADVANCE) or "off") == "on" and placed > 0
        about = lambda key: params[f"confirm_{key}_{how}"] if how != "none" else 0.0
        big, value = _large(ref["typical_basket"], params) if advance else (0.0, 0.0)

        before, after_confirming = ref["rate"], ref["raw"] * (1 - about("catch"))
        confirmed = banded(after_confirming, ref["event"], params)[1]
        usual, rate = banded(after_confirming * (1 - params["advance_cut"] * big),
                             ref["event"], params)
        # Good orders lost: to the check itself, and to large buyers who fear
        # paying first a store they do not trust.
        lost_any = placed * (1 - before) * about("loss")
        lost_big = placed * (1 - before) * big * _by_rating(
            team.rating, "advance_loss_weak", "advance_loss_strong", params)
        lost = lost_any + lost_big
        # Bad orders caught, confirmation first. Some of them become sales.
        first = (before - confirmed) / (before - rate) if before > rate else 1.0
        kept_first = params["confirm_conversion_calls"] if how == "calls" else 0.0
        kept = first * kept_first + (1 - first) * params["advance_conversion"]
        caught = 0.0
        if how != "none" or advance:
            caught = max(0.0, (placed * (before - rate) + rate * lost) / (1 - (1 - kept) * rate))
        stopped = (1 - kept) * caught
        shipped = placed - stopped - lost
        left = n - stopped - lost

        # The advance stops large orders, so what ships has a smaller basket.
        # So do the refusals left: a large order caught was never going to be paid
        # for, and taking it out of refusals at an average value would book the
        # difference as lost sales.
        basket, upfront, refused_basket = 1.0, 0.0, 1.0
        if big > 0 and left > 0:
            gone = lost_big + (1 - first) * caught * (1 - params["advance_conversion"])
            rest = stopped + lost - gone
            basket = (n - rest - gone * value / big) / left
            held = placed * value * (1 - rest / placed) - gone * value / big
            upfront = params["advance_share"] * max(0.0, held) / max(
                placed - rest - gone * value / big, 1e-9)
            still = placed * before - caught           # refused at the door
            if still > 0:
                refused_basket = max(0.0, placed * before - first * caught
                                     - (1 - first) * caught * value / big) / still / basket

        scale = left / n if n > 0 else 1.0
        orders[tid] = left
        ctx["sellable"][tid] *= scale
        ctx["ship_keep"][tid] *= scale
        for f in MP_FIELDS:
            if tid in ctx.get(f, {}):
                ctx[f][tid] *= scale
        cod_share = shipped / left if left > 0 else part
        if how != "none" or advance:
            ctx["prepaid_incentive_effect"][tid] = discount * (1 - cod_share)
        ref |= {"unchecked": before, "usual": usual, "rate": rate}
        ctx.setdefault("screen", {})[tid] = {
            "confirm": how, "advance": advance, "cod_placed": placed,
            "caught": caught, "converted": caught - stopped, "stopped": stopped,
            "lost_good": lost, "cod_shipped": shipped, "cod_share": cod_share, "scale": scale,
            "basket": basket, "refused_basket": refused_basket, "upfront": upfront, "large": big,
            "cost": placed * about("cost"),
            "contacts": placed * (about("contacts") + params["advance_contacts"] * big)}


def contacts(ctx, tid: str, params) -> float:
    """What the service team handles for the month's orders (M13). The usual
    contacts per order include some confirmation calls, taken out here so a store
    that confirms does not pay for them twice."""
    return (ctx["orders"][tid] * (params["ticket_rate"] - params["confirm_contacts_in_base"])
            + ctx["screen"][tid]["contacts"])
