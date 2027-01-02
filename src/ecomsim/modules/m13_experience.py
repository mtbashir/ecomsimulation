"""M13 - Experience, service & ratings.

Backlog carries forward and compounds into next round's ticket volume: a service
problem ignored for two rounds is not twice as bad, it is considerably worse.

Ratings converge at rating_convergence per round in BOTH directions, and feed
only the NEXT round's conversion. Reputation is slow to build and slow to lose.
"""
from __future__ import annotations

from .. import cod


def run(world, params, resolved, ctx) -> None:
    for team in world.teams.values():
        tid = team.team_id
        d = ctx["resolved"][tid]

        tickets = (
            (cod.contacts(ctx, tid, params) if ctx.get("cod_rules")
             else ctx["orders"][tid] * params["ticket_rate"])
            + team.cs_backlog
            + ctx["returned_orders"][tid] * params["backlog_return_coef"]
        )
        agents = int(d.get("10.1", team.cs_agents) or team.cs_agents)
        if ctx.get("engine_repairs") and d.get("10.1") == 0:
            agents = 0          # nobody, as entered, not last month's team
        team.cs_agents = agents
        capacity = agents * params["agent_capacity"] * params["round_months"]
        if "ai_cs" in team.capabilities:
            capacity *= params["ai_cs_multiplier"]

        team.cs_backlog = max(0.0, tickets - capacity)
        sla_hit = max(0.0, min(1.0, 1 - team.cs_backlog / max(tickets, 1.0)))

        pending = team.pending_gap_penalties.get(world.round, {})
        target = (
            params["rating_base"]
            + params["rating_aq_coef"] * team.quality_actual
            + params["rating_adr_coef"] * team.delivery_actual
            + params["rating_sla_coef"] * sla_hit
            + params["rating_pack_coef"] * ctx["packaging"][tid]
            - pending.get("rating", 0.0)
        )
        if ctx.get("cod_rules") and ctx["screen"][tid]["confirm"] == "calls":
            # Customers like a call, as far as the team keeps up with its work.
            target += params["confirm_rating_calls"] * sla_hit
        target = max(1.0, min(5.0, target))
        team.rating += params["rating_convergence"] * (target - team.rating)

        # Website investment (5.1) closes part of the gap between today's
        # store and the best the tech stack allows. It was charged in M14 but
        # never reached ux_score, so the lever cost money and did nothing.
        # Updated here, after M8 has used this round's score, so the
        # improvement lands the month after the spend - as the form promises.
        spend = float(d.get("5.1", 0) or 0)
        if spend > 0:
            ceiling = getattr(team, "ux_ceiling", 0.75)
            gap = max(0.0, ceiling - team.ux_score)
            team.ux_score += gap * spend / (spend + params["ux_invest_half"])
        ctx.setdefault("ux_score", {})[tid] = team.ux_score

        team.nps = (
            100 * (0.42 * (team.rating - 3) + 0.30 * sla_hit
                   + 0.28 * team.delivery_actual) - 20
        )

        # Experience failure feeds NEXT round's churn (M12 reads this from ctx,
        # so it lands one round later by construction).
        # Persisted on the team so M12 sees it NEXT round - the lag is
        # deliberate, but it only exists if the value survives the round.
        team.experience_penalty = max(0.0, (4.0 - team.rating) / 2.0)
        ctx.setdefault("experience_penalty", {})[tid] = team.experience_penalty
        ctx.setdefault("cs_backlog", {})[tid] = team.cs_backlog
        ctx.setdefault("sla_hit", {})[tid] = sla_hit
        ctx.setdefault("rating", {})[tid] = team.rating
        ctx.setdefault("nps", {})[tid] = team.nps
        ctx.setdefault("cs_cost", {})[tid] = agents * params["cs_cost_per_agent"]
