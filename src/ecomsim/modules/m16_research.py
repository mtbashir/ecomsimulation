"""M16 - Research report generation.

    reported = true * bias * (1 + N(0, error_band/2))

seeded on (run_id, round, team, study_code). The seed must NOT include a
purchase counter: re-buying a study in the same round returns the identical
number, or teams re-buy to average out the noise and the uncertainty lesson
evaporates (docs/02, implementation rule 1).

Bias is separate from noise and never corrects on re-purchase, because bias is
a property of the SOURCE. Platform-reported ROAS is the worked example every
team meets for free.
"""
from __future__ import annotations

from .. import rng

PLATFORM_ROAS_BIAS = 1.32  # over-attributed by 25-40%

# Not sold in a game on engine_repairs, because nothing in the game can act on
# them: there is no private label and no quick commerce to enter.
WITHDRAWN_STUDIES = frozenset({"MR-18", "MR-20"})


def run(world, params, resolved, ctx) -> None:
    for team in world.teams.values():
        tid = team.team_id
        d = ctx["resolved"][tid]

        purchased = d.get("12.1") or []

        reports: dict[str, dict] = {}

        # Studies bought earlier that land now. They carry the numbers as they
        # stood when the study was commissioned, which is the whole point of a
        # lagged study: the answer is real, and it is a month out of date.
        still_waiting = []
        for q in team.queued_reports:
            if q["deliver"] <= world.round:
                reports[q["code"]] = dict(q["report"], status="lagged")
            else:
                still_waiting.append(q)
        team.queued_reports = still_waiting

        for code in purchased:
            if not _exists(params, code):
                continue
            study = params.study(code)
            report = _generate(world, params, ctx, tid, study)
            lag = int(study["lag_rounds"])
            if lag > 0:
                team.queued_reports.append(
                    {"code": code, "deliver": world.round + lag, "report": report})
                continue
            reports[code] = report

        ctx.setdefault("reports", {})[tid] = reports
        team.reports[world.round] = reports

        # Free but biased - the most instructive line in the sim.
        marketing = ctx["pnl"][tid]["marketing"]
        true_roas = ctx["net_revenue"][tid] / marketing if marketing > 0 else 0.0
        ctx.setdefault("roas_true", {})[tid] = true_roas
        ctx.setdefault("roas_reported", {})[tid] = true_roas * PLATFORM_ROAS_BIAS


def _exists(params, code: str) -> bool:
    return any(s["code"] == code for s in params.studies)


def read_study(world, params, ctx, tid: str, code: str) -> dict:
    """One study, read now: what a team buying it at set-up is handed."""
    return _generate(world, params, ctx, tid, params.study(code))


def _generate(world, params, ctx, tid: str, study: dict) -> dict:
    code = str(study["code"])
    forward = _forward_view(world, params, ctx, tid, code)
    if forward is not None:
        return forward | {"as_of_round": world.round, "status": "ok"}

    true_value = _true_value(world, params, ctx, tid, code)
    if true_value is None:
        return {"status": "no_data"}

    biased = true_value * float(study["bias"])
    band = float(study["error_band"])
    epsilon = rng.normal(world.run_id, world.round, tid, "study",
                         0.0, band / 2, study["code"]) if band > 0 else 0.0
    out = {
        "as_of_round": world.round,
        "reported": biased * (1 + epsilon),
        "error_band": band,
        "status": "ok",
    }
    out |= _beside(world, params, ctx, tid, code, out["reported"])
    similar = ctx.get("price_view", {}).get(tid, {}).get("similar")
    if code == "MR-02" and similar:
        # Games with price memory: what stores like this one charge, against
        # the catalogue, with its own error inside the same band.
        out["similar"] = similar * (1 + rng.normal(
            world.run_id, world.round, tid, "study", 0.0, band / 2, code, "similar"))
    return out


def _beside(world, params, ctx, tid: str, code: str, reported: float) -> dict:
    """What a study says beside its number, in a game on engine_repairs."""
    if not ctx.get("engine_repairs"):
        return {}
    if code == "MR-12":
        return {"basis": "incremental"}
    if code == "MR-13":
        ranks = ctx["mp_rank"]
        return {"rank": 1 + sum(r > ranks[tid] for r in ranks.values()), "listed": len(ranks)}
    if code == "MR-15":
        return {"stated": ctx["courier_success"][tid]
                / (ctx.get("events", {}).get("courier_success_mult", 1.0) or 1.0)}
    if code == "MR-16":
        parts = ctx["return_parts"][tid]
        total = sum(parts.values())
        return {"parts": {k: reported * v / total if total > 0 else 0.0
                          for k, v in parts.items()}}
    return {}


def _forward_view(world, params, ctx, tid: str, code: str):  # noqa: C901
    """Studies whose value is what they say about the NEXT rounds.

    This is what makes research worth buying: MR-01 shows the seasonal peaks,
    MR-17 shows the lead-time shock coming, MR-05 names the events it catches.
    Forewarning is probabilistic and seeded, so it cannot be re-rolled.
    """
    from .m01_market import SEASON
    from .m02_events import SCHEDULED

    if code == "MR-01":
        idx = {}
        for ahead in (1, 2, 3):
            r = world.round + ahead
            raw = SEASON[(r - 1) % len(SEASON)]
            eps = rng.normal(world.run_id, world.round, tid, "study", 0.0, 0.04, code, r)
            idx[r] = round(raw * (1 + eps), 3)
        return {"seasonal_index": idx} | _category_sizes(world, params, ctx, tid)

    if code == "MR-17":
        view = {}
        for ahead in (1, 2):
            r = world.round + ahead
            ev = SCHEDULED.get(r)
            shock = bool(ev and "lead_time_mult" in ev[1])
            seen = rng.chance(0.70, world.run_id, world.round, tid, "study", code, r)
            view[r] = {"lead_time_mult": ev[1]["lead_time_mult"] if (shock and seen) else 1.0}
        return {"lead_time_forecast": view}

    if code == "MR-05":
        r = world.round + 1
        ev = SCHEDULED.get(r)
        if ev and rng.chance(0.60, world.run_id, world.round, tid, "study", code, r):
            return {"warning": {"round": r, "event": ev[0]}}
        return {"warning": None}

    if code == "MR-06":
        # The hidden weights themselves. Nothing else reveals what a segment
        # actually trades off, which is why it is the dearest customer study.
        if ctx.get("engine_repairs") and ctx.get("positioning"):
            # What demand reads in a game on the positioning rules (M7).
            return {"basis": "positioning", "segments": [
                {"code": seg["code"], "name": seg["name"], "share": float(seg["share"]),
                 "repeat_propensity": float(seg["repeat_propensity"]),
                 "accepts_new": 1 + float(seg["accept_new"]),
                 "accepts_earned": 1 + float(seg["accept_earned"]),
                 "worth_pull": float(seg["worth_pull"]), "price_pull": float(seg["price_pull"]),
                 "availability": float(seg["w_availability"]), "range": float(seg["w_fit"])}
                for seg in params.segments]}
        return {"segments": [
            {"code": seg["code"], "name": seg["name"],
             "share": float(seg["share"]),
             "repeat_propensity": float(seg["repeat_propensity"]),
             "weights": {k[2:]: float(seg[k]) for k in seg
                         if k.startswith("w_")}}
            for seg in params.segments]}

    if code == "MR-19":
        # The dossier has to BE the three studies, not name them. It returned a
        # list of codes, so the dearest study in the catalogue delivered nothing
        # a team could read - and cost 15,000 more than buying its own contents
        # separately. Each part keeps its own bias and error band, because the
        # dossier does not make a noisy estimate less noisy.
        parts = {}
        for part in ("MR-02", "MR-03", "MR-04"):
            if _exists(params, part):
                parts[part] = _generate(world, params, ctx, tid,
                                        params.study(part))
        return {"bundles": parts, "competitor_stock": _rival_cover(world, params, ctx, tid)}

    return None


def _category_sizes(world, params, ctx, tid: str) -> dict:
    """MR-01's other half: the orders each category has to give this month.

    Only in a game where categories are markets of their own (M7, category
    pools). These are the orders M7 opened to every store and rival, so repeat
    orders from a store's own customers come on top. They are valued at the
    catalogue's prices, so orders x items x price gives the rupees shown. Each
    category carries its own error within the study's band.
    """
    pools = ctx.get("share_detail", {}).get("category_pools") or {}
    if not pools:
        return {}
    from .. import mix

    band = float(params.study("MR-01")["error_band"])
    units, basket = mix.market_units(params), mix.category_basket(params)
    rows = []
    for cat, orders in pools.items():
        price = (sum(w * float(params.sku(c)["list_price"]) for c, w in units[cat].items())
                 / (sum(units[cat].values()) or 1.0))
        read = orders * (1 + rng.normal(world.run_id, world.round, tid, "study",
                                        0.0, band / 2, "MR-01", cat))
        items = basket[cat] * params["units_per_order"]
        rows.append({"category": cat, "orders": read, "items": items,
                     "size": read * items * price})
    market = sum(r["size"] for r in rows) or 1.0
    for r in rows:
        r["share"] = r["size"] / market
    return {"error_band": band, "market": market,
            "categories": sorted(rows, key=lambda r: -r["size"])}


def _rival_cover(world, params, ctx, tid: str) -> float | None:
    """Weeks of stock the rest of the field is sitting on, on average.

    The fourth thing MR-19's own note promises, and the one a competitor cannot
    infer from prices: a field carrying thin cover is a field about to be out
    of stock, and a field carrying deep cover is a field about to discount.
    """
    covers = []
    for other in world.teams.values():
        if other.team_id == tid or not other.history:
            continue
        covers.append(float(other.history[-1].get("weeks_cover", 0.0)))
    return sum(covers) / len(covers) if covers else None


def _true_value(world, params, ctx, tid: str, code: str):
    """What each study measures. Studies with no scalar answer return None."""
    if code == "MR-01":
        return world.category_size
    if code == "MR-02":
        return world.market_avg_price
    if code == "MR-03":
        total = sum(ctx["net_revenue"].values()) or 1.0
        return ctx["net_revenue"][tid] / total
    if code == "MR-07":
        return ctx["perception_gap"].get(tid, 0.0)
    if code == "MR-10":
        team = world.teams[tid]
        active = sum(c.active for c in team.cohorts) or 1.0
        return sum(c.churn_base * c.active for c in team.cohorts) / active
    if code == "MR-11":
        cacs = [v for v in ctx["cac_blended"].values() if v > 0]
        return sum(cacs) / len(cacs) if cacs else None
    if code == "MR-15":
        return ctx["courier_success"][tid]
    if code == "MR-16":
        return ctx["return_rate"][tid]

    team = world.teams[tid]
    if code == "MR-04":
        # What rivals are spending, estimated from the outside. The study's own
        # bias of 0.90 is what makes this deliberately understated.
        rivals = [sum(float(ctx["resolved"][o].get(k, 0) or 0)
                      for k in ("3.1", "3.2", "3.4", "3.9"))
                  for o in ctx["resolved"] if o != tid]
        return sum(rivals) / len(rivals) if rivals else None
    if code == "MR-08":
        return team.brand_equity
    if code == "MR-09":
        return ctx["nps"][tid]
    if code == "MR-12":
        # The flagship lesson: what the marketing actually contributed, against
        # the over-attributed number the platforms hand out for free.
        if ctx.get("engine_repairs"):
            # Against the same month with no ads (engine._without_ads).
            without = ctx.get("without_ads", {}).get(tid)
            ads = sum(float(ctx["resolved"][tid].get(c, 0) or 0) for c in ("3.1", "3.2", "3.4"))
            return (ctx["net_revenue"][tid] - without) / ads if without is not None and ads > 0 else None
        marketing = ctx["pnl"][tid]["marketing"]
        return ctx["net_revenue"][tid] / marketing if marketing > 0 else None
    if code == "MR-13":
        d = ctx["resolved"][tid]
        if not d.get("4.1") or str(d.get("4.1")) == "off":
            return None          # nothing to rank if you are not listed
        if ctx.get("engine_repairs"):
            return ctx["mp_sessions"][tid] / max(params["mp_pool_sessions"], 1.0)
        return ctx["net_revenue"][tid] / max(sum(ctx["net_revenue"].values()), 1.0)
    if code == "MR-14":
        return team.creative_quality
    if code == "MR-18":
        return ctx["assortment_fit_mean"][tid]
    if code == "MR-20":
        # Readiness is delivery speed and stock depth, which is what quick
        # commerce actually demands of you.
        return 0.5 * ctx["sla_attainment"][tid] + 0.5 * ctx["instock_ratio"][tid]
    return None
