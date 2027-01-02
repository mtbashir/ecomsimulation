"""M11 - Returns (one-round lag).

Returns come from LAST round's deliveries, carrying the perception-gap
multiplier M5 queued a round earlier. Free returns raise the return rate and
also raise conversion and repeat rate - the net is genuinely ambiguous and
depends on margin, which is the point.
"""
from __future__ import annotations

from .. import mix


def run(world, params, resolved, ctx) -> None:
    for team in world.teams.values():
        tid = team.team_id
        pending = team.pending_gap_penalties.get(world.round, {})

        rate = (
            params["return_base"]
            * pending.get("return_mult", 1.0)
            * (1 + params["return_quality_coef"] * (1 - team.quality_actual))
            * ctx["return_policy_mult"][tid]
            * _sku_propensity(team, params)
        )
        rate = max(0.0, min(0.6, rate))

        returned_orders = team.delivered_prev * rate
        recovered = returned_orders * params["resell_rate"]

        ctx.setdefault("return_rate", {})[tid] = rate
        ctx.setdefault("returned_orders", {})[tid] = returned_orders
        ctx.setdefault("returns_recovered", {})[tid] = recovered

        if getattr(world, "engine_repairs", False):
            # Why they came back, for MR-16: each reason takes the share of the
            # rate that it added, so the three add up to the rate.
            fair = rate / pending.get("return_mult", 1.0)
            sound = fair / (1 + params["return_quality_coef"] * (1 - team.quality_actual))
            ctx.setdefault("return_parts", {})[tid] = {
                "expectation": rate - fair, "quality": fair - sound, "ordinary": sound}
            _restock_returns(team, params, ctx, rate)

        # Set after the calculation: this round's deliveries drive next round's returns.
        team.delivered_prev = ctx["delivered"][tid]


def _restock_returns(team, params, ctx, rate: float) -> None:
    """Which units came back, and the resellable ones on their way to the shelf.

    The rate applies to the units delivered last month. Products customers
    send back more often make up more of them, and none comes back more than
    it was delivered. Each is valued at what it cost when it was shipped.
    Units that can be resold join the refused parcels M10 staged and are on
    the shelf next month; M14 writes the rest off.
    """
    tid = team.team_id
    sent = getattr(team, "delivered_units", None) or {}
    pull = {c: v["units"] * float(params.sku(c)["return_propensity"]) for c, v in sent.items()}
    total = sum(pull.values())
    back = {}
    units = rate * sum(v["units"] for v in sent.values())
    for c, v in sent.items():
        n = min(v["units"], units * pull[c] / total) if total > 0 else 0.0
        back[c] = {"units": n, "cost": v["cost"] * n / v["units"] if v["units"] > 0 else 0.0}
    ctx.setdefault("returned_units", {})[tid] = back
    pending = team._pending_rto_units
    for c, v in back.items():
        held, more = pending.get(c, 0.0), v["units"] * params["resell_rate"]
        pending[c] = held + more
        was, fx = team.pending_fx.get(c, 1.0), sent[c].get("fx", 1.0)
        if more > 0 and (was != 1.0 or fx != 1.0):     # averaged over the units coming back
            team.pending_fx[c] = (held * was + more * fx) / (held + more)
    # After the calculation, as with delivered_prev below.
    team.delivered_units = ctx["parcels"][tid]["delivered"]


def _sku_propensity(team, params) -> float:
    """Return propensity of what was delivered last month, by its product mix:
    a store selling more serum takes more back."""
    shares = mix.demand_shares(team, params)
    return sum(float(params.sku(c)["return_propensity"]) * s for c, s in shares.items())
