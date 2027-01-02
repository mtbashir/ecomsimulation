"""M12 - Customer ledger.

Cohorts are tracked individually, and churn and frequency are set by the
ACQUISITION CHANNEL, not a global constant. The deal_driven row at churn 0.44
is what makes discounting a trap: the cohort costs the same CAC and returns a
quarter of the lifetime value (docs/07 M12).

LTV is computed from this ledger, never from a formula applied to averages.
"""
from __future__ import annotations

from .. import marketplace
from ..state import Cohort

PAID_DECISIONS = {
    "meta": "3.1", "google_search": "3.2", "tiktok": "3.4",
}
DEAL_THRESHOLD = 0.25


def run(world, params, resolved, ctx) -> None:
    for team in world.teams.values():
        tid = team.team_id
        orders = ctx["orders"][tid]
        pending = team.pending_gap_penalties.get(world.round, {})

        repeat_demand = _age_cohorts(team, params, ctx, pending, world)
        if ctx.get("engine_repairs"):
            # The repeat orders M7 and M8 put in this month's orders, so one lost
            # to price memory or a broken promise is not booked as a new customer.
            # Nor is one lost with cash on delivery (ship_keep, M8).
            repeat_demand = (ctx["repeat_demand"][tid] * ctx.get("ship_keep", {}).get(tid, 1.0)
                             + ctx.get("mp_repeat_orders", {}).get(tid, 0.0))
        # Repeat customers are rationed alongside everyone else when supply or
        # traffic binds. If repeat demand routinely exceeds total orders the
        # cohort seed is inconsistent with the baseline, so say so rather than
        # silently reporting 100% repeat and zero CAC.
        repeat_orders = min(repeat_demand, orders)
        if repeat_demand > orders * 1.05:
            ctx.setdefault("warnings", []).append(
                f"{tid} r{world.round}: repeat demand {repeat_demand:,.0f} "
                f"exceeds orders {orders:,.0f} - cohort seed inconsistent"
            )
        new_orders = max(0.0, orders - repeat_orders)
        new_customers = new_orders / params["first_order_units"]

        # Buyers won on the marketplace belong to it: their own cohort, with
        # the marketplace's churn and frequency (decision 4.1).
        mp_new = min(ctx.get("mp_new_orders", {}).get(tid, 0.0), new_orders)
        own_new = (new_orders - mp_new) / params["first_order_units"]
        aff_new = own_new * ctx.get("affiliate_share", {}).get(tid, 0.0)
        if own_new - aff_new > 0:
            _add_cohort(team, world, params, ctx, own_new - aff_new)
        if aff_new > 0:
            # Partner-won customers: the affiliate channel's churn and frequency
            # (a deep discount still makes them deal-driven).
            _add_cohort(team, world, params, ctx, aff_new, channel="affiliate")
        if mp_new > 0:
            _add_cohort(team, world, params, ctx, mp_new / params["first_order_units"],
                        channel=marketplace.CHANNEL)

        active = sum(c.active for c in team.cohorts)
        ctx.setdefault("repeat_orders", {})[tid] = repeat_orders
        ctx.setdefault("new_orders", {})[tid] = new_orders
        ctx.setdefault("new_customers", {})[tid] = new_customers
        ctx.setdefault("active_customers", {})[tid] = active
        ctx.setdefault("repeat_order_share", {})[tid] = (
            repeat_orders / orders if orders > 0 else 0.0
        )
        ctx.setdefault("ltv", {})[tid] = _ltv(team, params, ctx)


def _age_cohorts(team, params, ctx, pending, world=None) -> float:
    """Churn each cohort, then count the repeat orders the survivors place.

    A marketplace cohort is out of reach of the team's CRM, and orders again
    only through the marketplace - so only in a month the team is listed.
    """
    experience_penalty = team.experience_penalty   # set by M13 last round
    retention_effect = ctx.get("retention_effect", {}).get(team.team_id, 0.0)
    repeat_mult = ctx.get("repeat_mult", {}).get(team.team_id, pending.get("repeat_mult", 1.0))
    on_marketplace = marketplace.listed(ctx["resolved"][team.team_id])

    repeat_orders = 0.0
    for cohort in team.cohorts:
        bought_there = marketplace.is_marketplace(cohort)
        reach = 0.0 if bought_there else retention_effect
        churn = (
            cohort.churn_base
            * (1 + params["churn_experience_coef"] * experience_penalty)
            * (1 - params["churn_retention_coef"] * reach)
        )
        cohort.active *= max(0.0, 1 - max(0.0, min(0.95, churn)))
        if bought_there and not on_marketplace:
            continue
        repeat_orders += (cohort.active * cohort.freq * repeat_mult
                          * params["cohort_freq_scale"]
                          * (1 + 0.45 * reach))

    team.cohorts = [c for c in team.cohorts if c.active > 1.0]
    return repeat_orders


def _add_cohort(team, world, params, ctx, customers: float, channel: str | None = None) -> None:
    """Stamp the new cohort with the channel mix that acquired it.

    A team discounting past 25% acquires Deal Hunters whatever channel the
    spend went through, and they churn at 0.44.
    """
    if ctx["discount"][team.team_id] > DEAL_THRESHOLD:
        channel = "deal_driven"
    elif channel is None:
        channel = _dominant_channel(team, ctx)

    ch = params.channel(channel)
    quality = _segment_quality(team, params, ctx)
    team.cohorts.append(Cohort(
        acquired_round=world.round,
        channel=channel,
        active=customers,
        # Who you won matters as much as where you won them. A Quality-Loyalist
        # cohort comes back more often and leaves more slowly than a Deal-Hunter
        # one acquired through the same channel at the same cost.
        churn_base=float(ch["churn_base"]) / quality,
        freq=float(ch["freq_per_round"]) * quality,
    ))


def _segment_quality(team, params, ctx) -> float:
    """How good this month's new customers are, against the market average.

    1.0 is a cohort drawn in the same proportions as the market. Above 1.0 the
    team pulled disproportionately from segments that come back; below it, from
    segments that do not. Normalising against the market average is what keeps
    a team that states no preference exactly where it was.
    """
    mix = ctx.get("segment_mix", {}).get(team.team_id)
    if not mix:
        return 1.0
    propensity = {s["code"]: float(s["repeat_propensity"]) for s in params.segments}
    market = sum(float(s["share"]) * propensity[s["code"]] for s in params.segments)
    drawn = sum(share * propensity.get(code, 1.0) for code, share in mix.items())
    ratio = drawn / market if market > 0 else 1.0
    span = params["segment_quality_span"]
    return max(1 / span, min(span, 1 + params["segment_quality_coef"] * (ratio - 1)))


def _dominant_channel(team, ctx) -> str:
    d = ctx["resolved"][team.team_id]
    spends = {c: float(d.get(dec, 0) or 0) for c, dec in PAID_DECISIONS.items()}
    if not any(spends.values()):
        return "organic"
    return max(spends, key=spends.get)

def _ltv(team, params, ctx) -> float:
    """Lifetime contribution per acquired customer, from the cohort ledger.

    Margin is contribution BEFORE marketing. LTV is compared against CAC, and
    CAC is the marketing cost - charging it inside the margin as well subtracts
    acquisition twice, which made every team's LTV:CAC read about 0.25.

    The acquisition order counts. A customer's first purchase is theirs;
    excluding it measures repeat value, not lifetime value.
    """
    tid = team.team_id
    aov = (ctx.get("aov_paid") or ctx.get("aov", {})).get(tid, params["aov_base"])
    margin = _pre_marketing_margin(tid, params, ctx)
    horizon = int(params["ltv_horizon_months"] / params["round_months"])
    scale = params["cohort_freq_scale"]

    active_total = sum(c.active for c in team.cohorts) or 1.0
    ltv = 0.0
    for cohort in team.cohorts:
        weight = cohort.active / active_total
        survival, orders = 1.0, 1.0          # the acquisition order
        for _ in range(horizon):
            orders += survival * cohort.freq * scale
            survival *= 1 - cohort.churn_base
        ltv += weight * orders * aov * margin
    return ltv


def _pre_marketing_margin(tid: str, params, ctx) -> float:
    """Gross profit less fulfilment, RTO, returns and payment costs, over net
    revenue. Marketing is deliberately excluded - see _ltv."""
    pnl = ctx.get("pnl", {}).get(tid)
    if not pnl or pnl["net_revenue"] <= 0:
        return max(params["gross_margin_base"] - 0.14, 0.02)
    # Gross profit is already after the write-off, which return_cost includes.
    returns = pnl["return_shipping"] if ctx.get("engine_repairs") else pnl["return_cost"]
    above = (pnl["gross_profit"] - pnl["fulfilment"] - pnl["rto_cost"]
             - returns - pnl["payment_costs"] - pnl["commission"])
    return max(above / pnl["net_revenue"], 0.02)
