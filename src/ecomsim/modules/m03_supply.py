"""M3 - Supply arrival & inventory.

Stock constrains what can be sold, which is why this runs before M8. Lead time
is drawn, not fixed: forecasting AI does not shorten it, it improves the team's
visibility of it, which is the honest modelling of what forecasting does.
"""
from __future__ import annotations

import math

from .. import lowcost, mix, rng

SUPPLIER_DEFAULT = "B"
GAP_DAMPING = 0.5


def run(world, params, resolved, ctx) -> None:
    events = ctx.get("events", {})
    round_days = 30.44 * params["round_months"]

    for team in world.teams.values():
        tid = team.team_id
        d = ctx["resolved"][tid]

        opening = dict(team.inventory)
        received = _land_arrivals(team, world.round)
        returned = _return_rto_units(team)
        supplier = dict(_supplier(params, d))
        _send_back_off_range(team, world, params, d, supplier)
        _team_returns(team, world, params, d, supplier)
        to_supplier = _return_to_supplier(team, ctx)
        # The month's stock movements, product by product, for the workbook.
        ctx.setdefault("stock_moves", {})[tid] = {
            "open": opening, "received": received, "returned": returned,
            "to_supplier": to_supplier}

        ctx.setdefault("supplier_quality", {})[tid] = float(supplier["quality_index"])
        ctx.setdefault("supplier", {})[tid] = supplier

        _publish_forecast(team, world, params, ctx)
        _learn_lead_time(team, events)
        _place_orders(team, world, params, ctx, d, supplier, events, round_days)
        _place_listing_order(team, world, params, ctx, d, supplier, events, round_days)
        if getattr(world, "positioning_rules", False):
            ctx.setdefault("buying_discount", {})[tid] = getattr(team, "buying_discount", 0.0)
            bought = ctx.get("purchase", {}).get(tid, {}).get("bought", 0.0)
            ctx.setdefault("next_buying", {})[tid] = bought - sum(to_supplier.values())

        units_available = sum(team.inventory.values())
        ctx.setdefault("stock_capacity", {})[tid] = (
            units_available / mix.units_per_order(team, params)
        )
        ctx.setdefault("instock_ratio", {})[tid] = _instock_ratio(team, params)


def landed_index(team, code: str, d=None) -> float:
    """How this team's own choices scale the cost of one product.

    Sourcing is chosen per product - at founding, and again any month the team
    wants to move a line. This month's choice wins; otherwise the founding one
    stands. A going-concern team chose neither, so it lands at 1.0 and nothing
    below it changes.
    """
    from ..founding import cost_multiplier
    from .m00_resolve import monthly_sourcing

    terms = lowcost.cost_factor(team)          # 1.0 until large regular orders earn less
    switched = monthly_sourcing(d or {}).get(code)
    if switched:
        tier = getattr(getattr(team, "founding", None), "tier", "mainstream")
        return cost_multiplier(switched, tier) * terms
    return team.sku_cost_index.get(code, team.cost_multiplier) * terms


def sourcing_of(team, code: str, d=None) -> str:
    """Where this product is coming from this month."""
    from .m00_resolve import monthly_sourcing
    return (monthly_sourcing(d or {}).get(code)
            or team.sku_sourcing.get(code, "mixed"))


def fx_multiplier(team, code: str, events, d=None) -> float:
    """A currency shock hits imported lines and leaves local ones alone.

    A team that never chose where its stock comes from - any going-concern
    game - takes the shock in full, exactly as it did before sourcing became a
    per-product decision. Choosing is what earns the shelter.
    """
    shock = events.get("import_cogs_mult", 1.0)
    if shock == 1.0 or not team.sku_sourcing:
        return shock
    from ..founding import fx_exposure
    return 1 + (shock - 1) * fx_exposure(sourcing_of(team, code, d))


def _supplier(params, d) -> dict:
    code = str(d.get("7.2", SUPPLIER_DEFAULT))
    try:
        return next(s for s in params.suppliers if s["code"] == code)
    except StopIteration:
        return next(s for s in params.suppliers if s["code"] == SUPPLIER_DEFAULT)


def _blend_fx(team, sku: str, units: float, fx: float) -> None:
    """Units reaching the shelf bring the currency cost they were bought at.

    The shelf keeps one multiplier per product: the average over the units on
    it, each unit counting once. So stock bought before a shock keeps its old
    cost, and a parcel coming back counts at what it cost when it went out.
    """
    index = getattr(team, "fx_index", None) or {}
    old = index.get(sku, 1.0)
    if units <= 0 or (fx == 1.0 and old == 1.0):
        return
    held = max(0.0, team.inventory.get(sku, 0.0))
    team.fx_index = {**index, sku: (held * old + units * fx) / (held + units)}


def _fx_of(world, team, codes, events, d) -> dict:
    """{"fx": {sku: multiplier}} for a purchase order in a game on the repairs."""
    if not getattr(world, "engine_repairs", False):
        return {}
    return {"fx": {c: fx_multiplier(team, c, events, d) for c in codes}}


def _land_arrivals(team, round_: int) -> dict[str, float]:
    """Put arrived purchase orders on the shelf; return what landed."""
    remaining, landed = [], {}
    for po in team.open_pos:
        if po["arrives"] <= round_:
            for sku, units in po["units"].items():
                _blend_fx(team, sku, units, (po.get("fx") or {}).get(sku, 1.0))
                team.inventory[sku] = team.inventory.get(sku, 0.0) + units
                landed[sku] = landed.get(sku, 0.0) + units
        else:
            remaining.append(po)
    team.open_pos = remaining
    return landed


def _return_rto_units(team) -> dict[str, float]:
    """RTO stock rejoins sellable inventory at the start of the next round.

    Structural decision: units are in transit during the round they fail, so
    they cannot be sold again until the next one.
    """
    pending = getattr(team, "_pending_rto_units", None)
    if pending:
        for sku, units in pending.items():
            _blend_fx(team, sku, units, (getattr(team, "pending_fx", None) or {}).get(sku, 1.0))
            team.inventory[sku] = team.inventory.get(sku, 0.0) + units
        team._pending_rto_units = {}
    return dict(pending or {})


def _return_to_supplier(team, ctx) -> dict[str, float]:
    """Send stock back to the supplier, at the refund agreed for it.

    The app sets `team.stock_returns` before the month runs; it is used once.
    Each line's refund and restocking fee scale with the units actually on the
    shelf, so a line that sold or shrank since the return was agreed refunds
    only what goes back. The refund lands in this month's cash (M15); any fee
    is a cost in this month's P&L (M14).
    """
    plan = getattr(team, "stock_returns", None) or {}
    sent, refund, fee = {}, 0.0, 0.0
    for sku, line in plan.items():
        agreed = float(line.get("units", 0.0))
        units = min(agreed, team.inventory.get(sku, 0.0))
        if agreed <= 0 or units <= 0:
            continue
        team.inventory[sku] = team.inventory.get(sku, 0.0) - units
        sent[sku] = units
        refund += float(line.get("refund", 0.0)) * units / agreed
        fee += float(line.get("fee", 0.0)) * units / agreed
    team.stock_returns = {}
    ctx.setdefault("supplier_refund", {})[team.team_id] = refund
    ctx.setdefault("restocking_fee", {})[team.team_id] = fee
    return sent


def _publish_forecast(team, world, params, ctx) -> None:
    """The demand forecast a team actually sees - deliberately imperfect.

    Inventory is only a real decision if the team has to judge under
    uncertainty. Perfect hindsight makes ordering arithmetic. The forecasting
    AI module (11.2) narrows this error rather than shortening lead time,
    which is the honest modelling of what forecasting does.
    """
    forecast, sd = demand_forecast(team, params, world.run_id, world.round)
    ctx.setdefault("demand_forecast", {})[team.team_id] = forecast
    ctx.setdefault("forecast_sd", {})[team.team_id] = sd


def demand_forecast(team, params, run_id, round_: int) -> tuple[float, float]:
    """(orders forecast for month `round_`, its error sd): what M3 orders from.

    Deterministic for the month, so the decisions form can show a team the
    order the engine will place for it before the month runs."""
    sd = params["forecast_error_sd"]
    if "forecasting" in team.capabilities:
        sd *= 1 - params["forecast_ai_error_reduction"]
    truth = _expected_orders(team, params)
    noise = rng.normal(run_id, round_, team.team_id, "forecast", 0.0, sd)
    return max(0.0, truth * (1 + noise)), sd


def _learn_lead_time(team, events) -> None:
    """Move the buyer's assumption toward what deliveries are actually doing.

    Half the gap a month: a slip that lands in month 5 is half absorbed by
    month 6 and mostly gone by month 7, which is roughly how long it takes a
    real buyer to stop treating a late shipment as a one-off. Forewarning is
    worth something precisely because this lag exists.
    """
    actual = events.get("lead_time_mult", 1.0)
    team.lead_time_belief += 0.5 * (actual - team.lead_time_belief)


def _place_orders(team, world, params, ctx, d, supplier, events, round_days) -> None:
    """Place the team's order, or fall back to the order-up-to policy.

    When decision 7.1 is enabled the team names the quantity - in total, or
    product by product - and lives with it. Otherwise the engine orders to cycle + pipeline + safety, working from the
    same imperfect forecast the team would have seen.

    Structural decision: a PO a team cannot pay for is DELAYED, not cancelled.
    Cancelling compounds a cash problem into a stock-out and accelerates the
    death spiral the scoring design works to avoid.
    """
    # Order up to cycle + pipeline + safety. The decision sets SAFETY stock;
    # cycle and lead-time cover are arithmetic, not a choice. Targeting safety
    # alone leaves every team structurally short by a round of consumption.
    total, lines = purchase_plan(d.get("7.1"))
    if total is not None:
        if total > 0:
            _commit_po(team, world, params, ctx, supplier, events, total, round_days,
                       lines=lines)
        return

    units = automatic_units(team, params, d, supplier, ctx["demand_forecast"][team.team_id])
    if units <= 0:
        return
    _commit_po(team, world, params, ctx, supplier, events, units, round_days)


def automatic_units(team, params, d, supplier, expected_orders: float) -> float:
    """The units the engine orders when 7.1 is left blank: order up to cycle +
    pipeline + safety cover. Zero or less means no order this month.

    The same arithmetic before the month runs and during it: the position is
    stock on the shelf, failed deliveries on their way back and everything on
    order, which is what the shelf plus open orders hold once arrivals land.
    """
    safety_weeks = float(d.get("7.5", 2.0) or 2.0)
    round_weeks = 4.33 * params["round_months"]
    # Plan against the lead time the team BELIEVES, not the one the event is
    # about to impose. Reading the shock multiplier here made the policy
    # clairvoyant: the month a supplier slipped, the order already covered the
    # slip, so a lead-time shock cost nothing and no warning about one could be
    # worth buying. A buyer finds out late, which is the whole point of MR-17.
    lead_weeks = (float(supplier["lead_time_days"]) * team.lead_time_multiplier
                  * team.lead_time_belief / 7)
    # Half a round of cycle stock, not a full one: an order goes out every
    # round, so the position only has to bridge half the review period plus
    # the lead time. A full round of cycle stock on top ties up roughly two
    # months of COGS, which this business cannot fund.
    target_weeks = round_weeks / 2 + lead_weeks + safety_weeks

    units_needed_per_week = expected_orders * mix.units_per_order(team, params) / round_weeks * (
        round_weeks / 4.33) / params["round_months"]

    on_hand = (sum(team.inventory.values())
               + sum((getattr(team, "_pending_rto_units", None) or {}).values()))
    on_order = sum(sum(po["units"].values()) for po in team.open_pos)
    gap = target_weeks * units_needed_per_week - (on_hand + on_order)

    # Steady replenishment plus a damped correction. Ordering only when the
    # position dips below target produces a large order every other round and
    # none in between, whipsawing cover and cash for no reason a team chose.
    consumption = units_needed_per_week * 4.33 * params["round_months"]
    return consumption + GAP_DAMPING * gap


def purchase_plan(value) -> tuple[float | None, dict[str, float] | None]:
    """Decision 7.1 as (total units, units by product).

    A number is a total, split across the range by what sold. A mapping names
    the units for each product; its total is their sum and a product it leaves
    out gets none. Blank is (None, None): the engine orders to the cover target.
    """
    if value is None or value == "":
        return None, None
    if isinstance(value, dict):
        lines = {str(c): max(0.0, float(u or 0)) for c, u in value.items()}
        return sum(lines.values()), lines
    return max(0.0, float(value)), None


def _commit_po(team, world, params, ctx, supplier, events, units, round_days,
               lines: dict[str, float] | None = None) -> None:
    moq = float(supplier["moq_units"])
    asked = units
    if lines:
        # Bought product by product: the team's own split, scaled up together
        # if it falls short of the supplier's minimum order.
        known = {s["code"] for s in params.skus}
        lines = {c: u for c, u in lines.items() if c in known and u > 0}
        asked = sum(lines.values())
        if asked <= 0:
            return
    units = max(asked, moq)
    ctx.setdefault("purchase", {})[team.team_id] = {
        "asked": asked, "bought": units, "moq": moq, "supplier": supplier["code"],
        "by_product": bool(lines)}

    arrives = _arrival(team, world, params, supplier, events, round_days, "leadtime")

    d = ctx["resolved"][team.team_id]
    alloc, cost = priced_order(team, params, d, supplier, units, lines, asked, events,
                               purchase_scale(world, params))

    # Loan rules: an order the team cannot fund is cut to what it can, and one
    # that cannot reach the supplier's minimum is not placed (ecomsim.loans).
    budget = ctx.get("po_budget", {}).get(team.team_id)
    if budget is not None and cost > budget:
        factor = max(0.0, budget) / cost if cost else 0.0
        purchase = ctx["purchase"][team.team_id]
        if units * factor < moq:
            purchase.update(bought=0.0, unfunded=units)
            return
        alloc = {c: u * factor for c, u in alloc.items()}
        cost *= factor
        purchase.update(bought=units * factor, unfunded=units * (1 - factor))

    team.open_pos.append({
        "placed": world.round, "arrives": arrives,
        "units": alloc, "cost": cost, "supplier": supplier["code"],
        **_fx_of(world, team, alloc, events, d),
    })
    ctx.setdefault("po_cost", {})[team.team_id] = \
        ctx.get("po_cost", {}).get(team.team_id, 0.0) + cost


def priced_order(team, params, d, supplier, units: float, lines=None, asked=None,
                 events=None, scale: float = 1.0) -> tuple[dict, float]:
    """(units by product, cost) of an order for `units` - already at the
    supplier's minimum - split and priced the way M3 places it."""
    # Split by what the team's own customers bought last month, filling the
    # lines that ran short first - not by the catalogue, which would restock
    # a store selling twice the usual hair oil with the usual hair oil.
    alloc = ({c: u * units / asked for c, u in lines.items()} if lines
             else mix.allocate(team, params, units))
    events = events or {}
    cost = sum(
        alloc[c] * float(params.sku(c)["unit_cost"]) * float(supplier["cost_index"])
        * landed_index(team, c, d) * fx_multiplier(team, c, events, d)
        for c in alloc
    ) * scale
    return alloc, cost


def purchase_scale(world, params) -> float:
    """The cost scale a purchase order is charged at.

    `cogs_scale` scales every SKU unit cost - cost of goods, stock value, the
    opening orders - and was missing from orders placed during the game, so
    stock cost about 5% more in cash than the P&L charged when it sold. A
    world built from engine 2.1.0 on charges orders at the same scale. A game
    already trading keeps the cost it started with. The currency shock is
    not part of this: it is on the order, and with the engine 2.16.0 repairs it
    follows the stock into the cost of goods as that stock sells (_blend_fx).
    """
    return params["cogs_scale"] if getattr(world, "scaled_purchases", False) else 1.0


def _arrival(team, world, params, supplier, events, round_days, label: str) -> int:
    """The month an order placed now lands.

    Ceiling, not rounding. Rounding let a 44-day shipment land inside a
    30-day month, so doubling a supplier's lead time changed nothing and the
    whole lead-time dimension - sourcing, supplier choice, the EV-03 shock -
    was invisible. A PO that takes longer than the month misses the month.
    """
    lead_days = (float(supplier["lead_time_days"]) * team.lead_time_multiplier
                 * events.get("lead_time_mult", 1.0))
    noise = 1 + rng.normal(world.run_id, world.round, team.team_id,
                           label, 0.0, params["lead_time_noise_sd"])
    lead_days *= max(0.4, noise)
    return world.round + max(1, math.ceil(lead_days / round_days))


def _place_listing_order(team, world, params, ctx, d, supplier, events,
                         round_days) -> None:
    """The first order for each product added to the range this month.

    A month of its expected sales, at the team's landed cost, on the
    supplier's normal terms. The product goes on sale when it lands. It is a
    first order for one or two lines, so the minimum order does not apply.
    """
    from .. import assortment
    added = ctx.get("range_adds", {}).get(team.team_id) or []
    if not added:
        return
    alloc = assortment.listing_units(team, params, added)
    arrives = _arrival(team, world, params, supplier, events, round_days, "listing")
    cost = sum(
        alloc[c] * float(params.sku(c)["unit_cost"]) * float(supplier["cost_index"])
        * landed_index(team, c, d) * fx_multiplier(team, c, events, d)
        for c in alloc) * purchase_scale(world, params)
    team.open_pos.append({"placed": world.round, "arrives": arrives, "units": alloc,
                          "cost": cost, "supplier": supplier["code"], "listing": True,
                          **_fx_of(world, team, alloc, events, d)})
    ctx.setdefault("po_cost", {})[team.team_id] = \
        ctx.get("po_cost", {}).get(team.team_id, 0.0) + cost
    team.pending_lines = dict(getattr(team, "pending_lines", None) or {})
    for c in added:
        team.pending_lines[c] = arrives


def _send_back_off_range(team, world, params, d, supplier) -> None:
    """In a game with range changes, stock of a product the team no longer
    sells goes back to the supplier, refunded less the restocking fee.

    That covers a product dropped this month, and stock of it still on its way
    when it was dropped, which comes back the month it lands.
    """
    if not getattr(world, "range_changes", False):
        return
    keep = set(team.active_skus) | set(getattr(team, "pending_lines", None) or {})
    rate = params["range_restocking_fee"]
    plan = dict(getattr(team, "stock_returns", None) or {})
    for code, units in team.inventory.items():
        if code in keep or code in plan or units < 0.5:
            continue
        cost = (units * float(params.sku(code)["unit_cost"]) * float(supplier["cost_index"])
                * landed_index(team, code, d) * params["cogs_scale"])
        plan[code] = {"units": units, "refund": cost * (1 - rate), "fee": cost * rate}
    team.stock_returns = plan


def _team_returns(team, world, params, d, supplier) -> None:
    """Stock the team chose to send back (decision 7.6), in games that offer
    it: the supplier keeps `supplier_return_fee` of the landed cost and refunds
    the rest. Never more than is on the shelf (_return_to_supplier scales it)."""
    from ..decisions import RETURN_DECISION
    asked = d.get(RETURN_DECISION)
    if not getattr(world, "supplier_returns", False) or not isinstance(asked, dict):
        return
    rate = params["supplier_return_fee"]
    plan = dict(getattr(team, "stock_returns", None) or {})
    for code, units in asked.items():
        units = min(max(0.0, float(units or 0)), team.inventory.get(code, 0.0))
        if code in plan or units < 0.5:
            continue
        cost = (units * float(params.sku(code)["unit_cost"]) * float(supplier["cost_index"])
                * landed_index(team, code, d) * params["cogs_scale"])
        plan[code] = {"units": units, "refund": cost * (1 - rate), "fee": cost * rate}
    team.stock_returns = plan


def _expected_orders(team, params) -> float:
    """Forecast from POTENTIAL demand, not realised orders.

    Forecasting on orders you failed to fulfil makes a stock-out
    self-perpetuating: you under-order, stock out again, and under-order
    further. Real bullwhip, but it should be a consequence of a team's safety
    stock policy, not unavoidable in the default case.
    """
    if team.history:
        recent = [max(h["orders"], h.get("sellable", h["orders"]))
                  for h in team.history[-3:]]
        return sum(recent) / len(recent)
    return params["baseline_team_revenue"] / params["aov_base"]


def _instock_ratio(team, params) -> float:
    """Demand-weighted, not a share of SKUs (docs/10 definitional decisions).

    Weighted by what this team's customers buy, so a gap on its best seller
    costs more than a gap on a line it barely sells.
    """
    shares = mix.demand_shares(team, params)
    return min(1.0, sum(s for c, s in shares.items() if team.inventory.get(c, 0.0) > 0))
