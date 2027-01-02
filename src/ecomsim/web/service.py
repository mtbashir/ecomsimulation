"""Bridge between the store and the engine.

The engine stays a pure function. Everything stateful - who submitted what,
which decisions are open, which parameters the instructor overrode - lives in
the database and is resolved here into the arguments `run_round` expects.
"""
from __future__ import annotations

import csv
import io
import json
import math

from dataclasses import asdict, replace

from .. import (assortment, bootstrap, cod, console, founding as founding_mod, naming, operating,
               params as P, version,
                report, scoring, targeting)
from ..decisions import LOAN_DECISIONS, REGISTRY, RETURN_DECISION, Resolver
from ..learning_modules import get_module
from ..engine import run_round
from ..io_csv import LIST_DECISIONS
from ..modules.m02_events import NAMES as EVENT_NAMES
from . import db

PURCHASE = "7.1"           # stock to buy: a total, or units product by product


def load_params(con):
    """Parameters with the instructor's overrides applied.

    Band violations raise, so a configuration that would break the model never
    reaches a cohort (docs/04).
    """
    g = db.game(con)
    over = dict(db.overrides(con))
    over["n_teams"] = len(db.accounts(con, "team"))
    if db.capital(con):
        over.setdefault("starting_cash", db.capital(con))
    over.setdefault("profit_scoring", int(db.profit_scoring(con)))
    params = P.load(over)
    if not db.setup_research(con):       # began before engine 2.6.0
        for s in params.studies:
            s["price"] = db.OLD_STUDY_PRICES.get(s["code"], s["price"])
    return params


def brands(con) -> dict[str, str]:
    """Each team's brand as it stands now, from the founding record: the one it
    chose, or renamed since. A team that never named one has none - never its
    free-text team name, which no page shows."""
    return {tid: naming.clean_brand((rec.get("config") or {}).get("brand_name"))
            for tid, rec in db.foundings(con).items()}


def team_labels(con, team_ids=None) -> dict[str, str]:
    """"Team 3 · MUSE" for every team: how every page names a team."""
    b = brands(con)
    ids = team_ids if team_ids is not None else [r["team_id"] for r in db.accounts(con, "team")]
    return {tid: naming.label(tid, b.get(tid)) for tid in ids}


def name_teams(con, world) -> None:
    """Put each team's current brand on a loaded world, so the reports, the
    console and the workbooks name a team as every other page does. The world
    blob keeps the brand it was built with; nothing stored is rewritten."""
    b = brands(con)
    for tid, team in world.teams.items():
        team.brand_name = b.get(tid, "")


def open_decisions(con, round_: int) -> list:
    """Decisions a team may set this round.

    The preset and unlock schedule give the default; the instructor's window
    overrides win either way, so a decision can be opened early or held back.
    """
    g = db.game(con)
    resolver = Resolver(preset=g["preset"], round_=round_)
    manual = db.windows(con, round_)
    # A game that started before range changes existed never offers them.
    off = set() if db.range_changes(con) else {assortment.DECISION}
    if not db.loans(con, round_):
        off |= set(LOAN_DECISIONS)       # the automatic credit line instead
    if not db.supplier_returns(con, round_):
        off.add(RETURN_DECISION)
    if not (db.category_pools(con, round_) and db.positioning_rules(con)):
        off.add(operating.DECISION)      # overheads were fixed before engine 2.11.0
    if not db.cod_rules(con):
        off |= set(cod.DECISIONS)        # checks on cash-on-delivery orders (2.17.0)
    # Withdrawn from the game (enabled in no preset): never open, whatever the
    # windows say - the engine would not act on it (m04_capability.WITHDRAWN).
    off |= {code for code, spec in REGISTRY.items() if not spec.presets}
    out = []
    for code, spec in REGISTRY.items():
        if code in off:
            continue
        by_preset = resolver.enabled(code) and resolver.unlocked(code)
        if manual.get(code, by_preset):
            out.append(spec)
    return sorted(out, key=_reading_order)


def form_decisions(con, round_: int) -> list:
    """The decisions a team sees on its form this month - and so the ones
    decision quality counts. The site-wide discount (2.2) has no tile: it is
    set product by product in the range grid, and the engine still reads it
    for the file runner and the scripted strategies."""
    from . import handbook as hb
    notes = rule_notes(con, load_params(con), hb.BUDGET_HELP, hb.PRICE_HELP, round_)
    return [replace(s, help=f"{s.help} {notes[s.code]}") if s.code in notes else s
            for s in open_decisions(con, round_) if s.code != "2.2"]


def shopper_budget(con, params, month: int | None = None) -> float:
    """How far items per order follow shoppers' budgets in this game (docs/03,
    mechanism 13), in `month` or the one being played. 0 in a game without the
    rule. M0 gives the engine the same figure."""
    if month is None:
        g = db.game(con)
        month = max(g["open_round"] or g["round"], 1)
    on = db.category_pools(con, month) and db.positioning_rules(con)
    return params["shopper_budget"] if on else 0.0


def price_memory(con, params, month: int | None = None) -> bool:
    """Whether customers remember a price above the fair one in this game
    (docs/03, mechanism 14), in `month` or the one being played."""
    if month is None:
        g = db.game(con)
        month = max(g["open_round"] or g["round"], 1)
    return (db.category_pools(con, month) and db.positioning_rules(con)
            and params["price_memory_strength"] > 0)


def rule_notes(con, params, budget: dict, price: dict, month: int | None = None) -> dict:
    """What to add to each decision's text for the rules this game runs on."""
    from .handbook import STANDING
    on = ([budget] if shopper_budget(con, params, month) else []) + (
        [price] if price_memory(con, params, month) else []) + (
        [STANDING] if db.positioning_rules(con) else [])
    return {code: " ".join(d[code] for d in on if code in d) for code in {c for d in on for c in d}}


def last_price_view(team) -> dict | None:
    """Last month's price and fair price, to the whole percent; None in a game
    without price memory, or before its first month."""
    view = team.history[-1].get("price_view") if team is not None and team.history else None
    return ({"price": round(view["price"], 2), "fair": round(view["fair"], 2)}
            if view else None)


def _reading_order(spec):
    """Groups and codes in the order a person counts, not in string order.

    Plain sorting puts G12 Finance second, between G1 and G2, and 2.10 before
    2.2 - which is how the form ended up opening on market research.
    """
    return (int(spec.group[1:]),
            tuple(int(part) for part in spec.code.split(".")))


def withdrawn_studies(con) -> frozenset:
    """Studies this game no longer sells (m16_research.WITHDRAWN_STUDIES)."""
    from ..modules.m16_research import WITHDRAWN_STUDIES
    return WITHDRAWN_STUDIES if db.engine_repairs(con) else frozenset()


def catalogue_options(params, name: str, hidden=frozenset()) -> list[dict]:
    """Readable choices for a decision backed by a reference table.

    The catalogues already carry names, prices and lead times. A student should
    see "Speed Express - PKR 210 per order, 97.5% delivered, 2.1 days", not the
    code ``speed``.
    """
    if name == "skus":
        return [{"value": r["code"], "label": r["name"],
                 "note": f'PKR {float(r["list_price"]):,.0f} - {r["tier"]}'}
                for r in params.skus]
    if name == "studies":
        return [{"value": r["code"], "label": r["name"],
                 "note": (f'PKR {float(r["price"]):,.0f}'
                          + (" - arrives next month"
                             if int(r["lag_rounds"]) else " - arrives this month")
                          + f' - +/- {float(r["error_band"]) * 100:.0f}%'
                          + (f' - {r["note"]}' if r.get("note") else ""))}
                for r in params.studies if r["code"] not in hidden]
    if name == "couriers":
        return [{"value": r["code"], "label": r["name"],
                 "note": (f'PKR {float(r["cost_per_order"]):,.0f} per order - '
                          f'{float(r["success_rate"]) * 100:.1f}% delivered - '
                          f'{float(r["avg_days"]):.1f} days - '
                          f'{float(r["rural_reach"]) * 100:.0f}% rural reach')}
                for r in params.couriers]
    if name == "suppliers":
        return [{"value": r["code"], "label": r["name"],
                 "note": (f'cost index {float(r["cost_index"]):.2f} - '
                          f'quality {float(r["quality_index"]):.0%} - '
                          f'{int(r["lead_time_days"])}-day lead time - '
                          f'minimum order {int(r["moq_units"]):,} units')}
                for r in params.suppliers]
    return []


def standing_choice(spec, previous, options) -> str:
    """How to describe "change nothing" for a choice, in that team's terms.

    "leave unchanged" tells a student nothing when they have never set the
    lever. Naming what they are actually on - last month's pick, or the
    standing default - does.
    """
    value = previous.get(spec.code, spec.default_when_disabled)
    if value is True:
        return "it switched on"
    if value is False or value in (None, ""):
        return "it as it is" if value is not False else "it switched off"
    labels = {o["value"]: o["label"] for o in options}
    labels.update({o[0]: o[1] for o in spec.options})
    return labels.get(str(value), str(value))


def default_shares(params, name: str) -> dict[str, float]:
    """An even-ish starting split, so the shares widget is never blank."""
    from ..modules.m10_fulfilment import DEFAULT_MIX
    if name == "couriers":
        return dict(DEFAULT_MIX)
    rows = catalogue_options(params, name)
    return {r["value"]: 1 / len(rows) for r in rows} if rows else {}


def coerce(code: str, raw):
    """Turn a form value into what the engine expects."""
    spec = REGISTRY[code]
    if spec.kind == "bundles":
        # {sku: {"price": float}} - the packs the team is offering.
        if not isinstance(raw, dict):
            return None
        out = {}
        for sku, cell in raw.items():
            price = str(cell.get("price") or "").replace(",", "").strip()
            try:
                out[sku] = {"price": float(price)} if price else {}
            except ValueError:
                raise ValueError(f"{sku}: {price!r} is not a price")
        return out or None
    if spec.kind == "grid":
        # {sku: {"price": float, "sourcing": str}} - only the lines the team
        # actually filled in, so a blank grid falls through to the founding
        # prices rather than overwriting them with zeros.
        if not isinstance(raw, dict):
            return None
        out = {}
        for sku, cell in raw.items():
            entry = {}
            price = str(cell.get("price") or "").replace(",", "").strip()
            if price:
                try:
                    entry["price"] = float(price)
                except ValueError:
                    raise ValueError(f"{sku}: {price!r} is not a price")
            disc = str(cell.get("discount") or "").replace("%", "").strip()
            if disc:
                try:
                    entry["discount"] = float(disc) / 100
                except ValueError:
                    raise ValueError(f"{sku}: {disc!r} is not a discount")
            if cell.get("sourcing"):
                entry["sourcing"] = str(cell["sourcing"])
            if entry:
                out[sku] = entry
        return out or None
    if spec.kind == "shares":
        if not isinstance(raw, dict):
            return None
        shares = {k: float(str(v).replace("%", "").strip() or 0) for k, v in raw.items()}
        # Accept either 0-1 or 0-100; a team typing "30" means 30 per cent.
        if sum(shares.values()) > 1.5:
            shares = {k: v / 100 for k, v in shares.items()}
        return shares if sum(shares.values()) > 0 else None
    if spec.kind == "range":
        # {"add": [sku], "drop": [sku]} - only what the team ticked.
        if not isinstance(raw, dict):
            return None
        out = {k: [str(c) for c in raw.get(k) or [] if c] for k in ("add", "drop")}
        out = {k: v for k, v in out.items() if v}
        return out or None
    if code in (PURCHASE, RETURN_DECISION) and isinstance(raw, dict):
        # Stock bought (or sent back) product by product: {sku: units}. A
        # blank line is none.
        out = {}
        for sku, units in raw.items():
            text = str(units or "").replace(",", "").strip()
            if text:
                try:
                    out[sku] = float(text)
                except ValueError:
                    raise ValueError(f"{sku}: {text!r} is not a number of units")
        return out or None
    if code in LIST_DECISIONS:
        if isinstance(raw, list):
            return [v for v in raw if v]
        return [v.strip() for v in str(raw).replace(",", ";").split(";") if v.strip()]
    if raw in (None, ""):
        return None
    if spec.kind in {"num", "pct", "curr"}:
        text = str(raw).replace(",", "").strip()
        if spec.kind == "pct":
            # The field is labelled "%" and shows its current value as a
            # percentage, so a percentage is what comes back: 15 means 15%,
            # not 1500%. The file runner keeps the 0.15 convention; this is
            # the form, where nobody should have to know that.
            return float(text.rstrip("%")) / 100
        if text.endswith("%"):
            return float(text[:-1]) / 100
        return float(text)
    if spec.kind == "select" and isinstance(spec.default_when_disabled, bool):
        return str(raw).lower() in {"true", "yes", "on", "1"}
    return raw


MAX_UNITS = P.load()["max_units_per_line"]


def _too_many(spec, units: float, sku: str = "") -> str:
    return (f"{spec.name}: {units:,.0f} units{' of ' + sku if sku else ''} is far more than "
            f"the market buys. Enter units, not rupees")


MAX_AGENTS = 500       # in the customer service team; most stores need 3-12


def _finite(value) -> bool:
    """Every number in a decision is an ordinary one."""
    if isinstance(value, dict):
        return all(_finite(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(_finite(v) for v in value)
    return not isinstance(value, float) or math.isfinite(value)


def validate(code: str, value) -> str | None:
    """Per-decision sanity, so a typo does not become a silent catastrophe."""
    spec = REGISTRY[code]
    if value is None:
        return None
    if not _finite(value):
        return f"{spec.name}: that is not a number"
    if spec.kind == "grid":
        for sku, cell in value.items():
            disc = cell.get("discount")
            if disc is not None and not 0 <= disc <= 0.6:
                return (f"{spec.name}: {sku} at {disc * 100:,.0f}% discount - "
                        f"anything past 60% is not a promotion, it is a mistake")
            price = cell.get("price")
            if price is None:
                continue
            if price <= 0:
                return f"{spec.name}: {sku} needs a price above zero"
            ref = float(params_sku_price(sku))
            if ref and price > ref * 4:
                return (f"{spec.name}: {sku} at {price:,.0f} is more than four "
                        f"times the market reference of {ref:,.0f}")
        return None
    if spec.kind == "shares":
        total = sum(float(v) for v in value.values())
        if abs(total - 1.0) > 0.01:
            return (f"{spec.name}: shares add up to {total * 100:.0f}%, "
                    f"they must add up to 100%")
        if any(float(v) < 0 for v in value.values()):
            return f"{spec.name}: a share cannot be negative"
        return None
    if code in (PURCHASE, RETURN_DECISION) and isinstance(value, dict):
        for sku, units in value.items():
            if float(units) < 0:
                return f"{spec.name}: {sku} cannot be negative"
            if code == PURCHASE and float(units) > MAX_UNITS:
                return _too_many(spec, float(units), sku)
        return None
    if code == PURCHASE and float(value) > MAX_UNITS * 20:
        return _too_many(spec, float(value))
    if spec.kind == "select" and spec.options:
        allowed = {o[0] for o in spec.options}
        if str(value) not in allowed:
            return f"{spec.name}: {value!r} is not one of the choices offered"
        return None
    if spec.kind == "pct" and not 0 <= float(value) <= 1:
        return f"{spec.name}: must be between 0% and 100%"
    if spec.kind in {"curr", "num"} and float(value) < 0:
        return f"{spec.name}: cannot be negative"
    if code == "10.1" and (float(value) > MAX_AGENTS or not float(value).is_integer()):
        return f"{spec.name}: must be a whole number from 0 to {MAX_AGENTS}"
    if spec.kind == "curr" and float(value) > 50_000_000:
        return f"{spec.name}: {float(value):,.0f} looks like a typo"
    return None


# --- The founding round ------------------------------------------------------------

def founding_from_form(form, params) -> founding_mod.Founding:
    """Build a Round 0 configuration from submitted form fields.

    Anything the team has not filled in keeps the default configuration's
    value, so a half-finished draft is still a valid object to price.
    """
    f = founding_mod.Founding.default(params)

    def text(name, fallback=""):
        return (form.get(name) or fallback).strip()

    def money(name, fallback=0.0):
        raw = str(form.get(name) or "").replace(",", "").strip()
        try:
            return float(raw)
        except ValueError:
            return fallback

    f.brand_name = text("brand_name", f.brand_name)
    f.positioning_statement = text("positioning_statement")
    f.categories = form.getlist("categories") or f.categories
    f.segment_priority = form.getlist("segment_priority") or f.segment_priority
    f.tier = text("tier", f.tier)
    f.model = text("model", f.model)
    f.assortment = form.getlist("assortment") or f.assortment
    # Category focus is what the range actually is, not a separate claim.
    f.categories = founding_mod.categories_of(f.assortment, params) or f.categories
    f.sourcing = text("sourcing", f.sourcing)
    f.tech_stack = text("tech_stack", f.tech_stack)
    f.fulfilment = text("fulfilment", f.fulfilment)
    f.cod_enabled = text("cod_enabled", "on") != "off"
    f.gateway = text("gateway", f.gateway)
    f.sourcing_by_sku = {}
    for key in form:
        if key.startswith("sourcing_"):
            code = key[len("sourcing_"):]
            how = (form.get(key) or "").strip()
            if how in founding_mod.SOURCING:
                f.sourcing_by_sku[code] = how
    f.prices = {}
    for key in form:
        if not key.startswith("price_"):
            continue
        code = key[len("price_"):]
        try:
            value = float(str(form.get(key) or "").replace(",", "").strip())
        except ValueError:
            continue
        if value > 0:
            f.prices[code] = value
    f.research = form.getlist("research")
    f.business_plan = text("business_plan")

    capital = params["starting_cash"]
    for slot in ("inventory", "marketing", "technology", "reserve"):
        if f"capital_{slot}" in form:
            setattr(f, f"capital_{slot}",
                    money(f"capital_{slot}", getattr(f, f"capital_{slot}")))
    for role in ("marketing", "ops", "cs", "analytics"):
        if f"head_{role}" in form:
            typed = str(form.get(f"head_{role}") or "").replace(",", "").strip()
            if not typed:
                continue                  # blank keeps the default
            try:
                people = float(typed)
                f.headcount[role] = int(people) if people.is_integer() else people
            except ValueError:
                f.headcount[role] = typed     # founding.validate says what is wrong
    f.target_repeat_share = money("target_repeat_share") / 100
    f.target_cac = money("target_cac")
    del capital
    return f


def founding_to_dict(f: founding_mod.Founding) -> dict:
    return {k: v for k, v in asdict(f).items()}


def founding_from_dict(d: dict, params) -> founding_mod.Founding:
    f = founding_mod.Founding.default(params)
    for key, value in (d or {}).items():
        if hasattr(f, key):
            setattr(f, key, value)
    # A set-up saved before these were checked still has to run.
    f.headcount = {role: founding_mod.headcount(f, role) for role in founding_mod.ROLES}
    for name in ("target_repeat_share", "target_cac"):
        if not math.isfinite(getattr(f, name) or 0):
            setattr(f, name, 0.0)
    return f


def product_catalogue(params, f: founding_mod.Founding, pools: bool = False) -> list[dict]:
    """The shelf a team is choosing from, priced and described.

    Cost moves with how the team sources and positions, so the catalogue is
    built against this team's current choices rather than being a static list.
    Demand share is the product's weight within its own category - which is
    what a category manager would actually be handed.
    """
    from .. import mix
    demand = mix.expected_shares([s["code"] for s in params.skus], params, pools)
    # Round 0 has no supplier decision yet, so quote the default one - the same
    # supplier the team will be buying from in month 1 unless it changes 7.2.
    baseline_supplier = float(next(
        sp for sp in params.suppliers if sp["code"] == "B")["cost_index"])
    rows = []
    for sku in params.skus:
        code = sku["code"]
        sourcing = founding_mod.sourcing_of(f, code)
        cost = founding_mod.unit_cost(sku, sourcing, f.tier, params,
                                      baseline_supplier)
        reference = founding_mod.reference_price(sku, f.tier)
        price = float((f.prices or {}).get(code) or reference)
        # Share of its own category. How the categories compare in size is
        # what MR-01 sells, so this page does not give it away.
        own = [s["code"] for s in params.skus if s["category"] == sku["category"]]
        share = demand[code] / (sum(demand[c] for c in own) or 1.0)
        against = share * len(own)          # 1.0 = an average line of its category
        returns = float(sku["return_propensity"])
        rows.append({
            "code": code, "name": sku["name"], "category": sku["category"],
            "tier": sku["tier"], "cost": cost, "reference": reference,
            "sourcing": sourcing,
            # Both costs, so the page can move the figure the moment the team
            # changes where a product comes from.
            "cost_local": founding_mod.unit_cost(
                sku, "local", f.tier, params, baseline_supplier),
            "cost_import": founding_mod.unit_cost(
                sku, "import", f.tier, params, baseline_supplier),
            "cost_mixed": founding_mod.unit_cost(
                sku, "mixed", f.tier, params, baseline_supplier),
            "lead_days": founding_mod.SOURCING[sourcing][1],
            "price": price, "chosen": code in f.assortment,
            "weight": demand[code], "demand_share": share,
            "demand": ("a leading line" if against >= 1.15
                       else "a mid-sized line" if against >= 0.85
                       else "a small line"),
            # Worded so it cannot be misread as customer loyalty. This is the
            # parcel coming back, not the customer.
            "returns": ("sent back more often than average" if returns >= 1.1
                        else "average rate of returns" if returns >= 0.9
                        else "seldom sent back"),
            "margin": (price - cost) / price if price > 0 else 0.0,
        })
    return rows


def blended_margin(rows: list[dict]) -> dict:
    """Gross margin across what the team has actually selected."""
    chosen = [r for r in rows if r["chosen"]]
    weight = sum(r["weight"] for r in chosen) or 1.0
    revenue = sum(r["price"] * r["weight"] for r in chosen)
    cost = sum(r["cost"] * r["weight"] for r in chosen)
    imported = sum(r["weight"] for r in chosen
                   if r["sourcing"] == "import")
    return {
        "lines": len(chosen),
        "avg_price": revenue / weight,
        "avg_cost": cost / weight,
        "gross_margin": (revenue - cost) / revenue if revenue > 0 else 0.0,
        "imported_share": imported / weight if weight else 0.0,
        "avg_lead_days": (sum(r["lead_days"] * r["weight"] for r in chosen)
                          / weight) if chosen else 0.0,
    }


def founding_preview(con, f: founding_mod.Founding) -> dict | None:
    """What this setup would produce in its first trading month.

    Run through the real engine rather than a parallel formula, so the preview
    cannot drift away from the game. Rivals are left at their defaults, which
    is exactly the caveat to put on it: this assumes an average market and
    ignores what everyone else is about to do.
    """
    if founding_mod.validate(f, load_params(con)):
        return None
    params = load_params(con)
    g = db.game(con)
    world = bootstrap.new_world(
        params, run_id=f"preview-{g['name']}",
        ai_competitors=g["ai_competitors"], ai_aggression=g["ai_aggression"],
        category_pools=db.category_pools(con, 1),
        positioning_rules=db.positioning_rules(con),
        engine_repairs=db.engine_repairs(con),
        cod_rules=db.cod_rules(con))
    subject = next(iter(world.teams))
    founding_mod.apply(f, world.teams[subject], params, launch_order=db.launch_order(con),
                       charge_research=db.setup_research(con))
    _set_rules(con, world, 1)
    run_round(world, params, {}, preset=g["preset"])
    h = world.teams[subject].history[-1]
    burn = -min(0.0, h["ebitda"])
    return {
        "orders": h["orders"], "aov": h["aov_net"],
        "revenue": h["pnl"]["net_revenue"],
        "gross_margin_pct": h["gross_margin_pct"],
        "contribution_margin_pct": h["contribution_margin_pct"],
        "ebitda": h["ebitda"], "cash": h["cash_balance"],
        "conversion_rate": h["conversion_rate"],
        "runway": (h["cash_balance"] / burn) if burn > 0 else None,
    }


def founding_reports(con, params, team_id: str, codes) -> dict[str, dict]:
    """The studies a team bought at set-up, as they read before trading.

    There is no business to measure yet, so they describe the market an
    average store would open into: the same month-1 market the projection on
    the set-up page runs. Seeded on the game, the team and month 0, so reading
    the page again never changes a number.
    """
    codes = [c for c in founding_mod.FOUNDING_RESEARCH if c in set(codes or [])]
    if not codes or not db.setup_research(con):
        return {}
    from ..modules import m16_research
    g = db.game(con)
    world = bootstrap.new_world(
        params, run_id=g["name"],
        ai_competitors=g["ai_competitors"], ai_aggression=g["ai_aggression"],
        category_pools=db.category_pools(con, 1),
        positioning_rules=db.positioning_rules(con),
        engine_repairs=db.engine_repairs(con),
        cod_rules=db.cod_rules(con))
    if team_id not in world.teams:
        return {}
    ctx = run_round(world, params, {}, preset=g["preset"])
    world.round = 0
    return {c: m16_research.read_study(world, params, ctx, team_id, c) for c in codes}


def apply_foundings(con, world, params) -> None:
    """Give every team the business it set up in Round 0.

    A team that never submitted keeps the default configuration. That is a
    deliberate choice: a team that misses setup should start at a plausible
    middle, not be eliminated before the first month.
    """
    saved = db.foundings(con)
    for row in db.accounts(con, "team"):
        team = world.teams.get(row["team_id"])
        if team is None:
            continue
        record = saved.get(row["team_id"])
        f = (founding_from_dict(record["config"], params) if record
             else founding_mod.Founding.default(params))
        if not founding_mod.validate(f, params):
            founding_mod.apply(f, team, params, launch_order=db.launch_order(con),
                               charge_research=db.setup_research(con))
            held = founding_reports(con, params, row["team_id"], f.research)
            if held:
                team.reports[0] = held
        team.brand_name = naming.clean_brand(f.brand_name) if record else ""


# Where the handbook lives. A decision tile cites a reference; this is what a
# team follows when the one-line help is not enough.
HANDBOOK = {"title": "Decision handbook", "path": "/handbook"}


def handbook_anchor(code: str) -> str:
    return "d" + code.replace(".", "-")


def handbook_entry(spec) -> dict:
    """What a hovered reference shows: what the lever is, and where it sits."""
    return {
        "code": spec.code,
        "name": spec.name,
        "help": spec.help,
        "guide": spec.guide,
        "url": f"{HANDBOOK['path']}#{handbook_anchor(spec.code)}",
    }


def handbook_page(con) -> dict:
    """Every decision, grouped as the form groups them, with the written
    guidance beside what the registry says and the facts the engine uses."""
    from . import handbook as hb
    from ..modules.m04_capability import PROJECTS
    from ..modules.m00_resolve import GATEWAY_SUCCESS
    params = load_params(con)
    g = db.game(con)
    open_now = ({s.code for s in open_decisions(con, g["open_round"])}
                if g["open_round"] else set())
    notes = rule_notes(con, params, hb.BUDGET_TRADEOFF, hb.PRICE_TRADEOFF)
    groups: dict[str, list] = {}
    # A game begun before these decisions existed never offers them.
    hidden = set() if db.range_changes(con) else {assortment.DECISION}
    if not db.positioning_rules(con):
        hidden.add(operating.DECISION)
    if not db.cod_rules(con):
        hidden |= set(cod.DECISIONS)
    for spec in sorted(REGISTRY.values(), key=_reading_order):
        if spec.code in hidden:
            continue
        entry = hb.ENTRIES.get(spec.code, {})
        guide = hb.GUIDES.get(entry.get("guide", ""))
        groups.setdefault(spec.group, []).append({
            "code": spec.code, "anchor": handbook_anchor(spec.code),
            "name": spec.name, "help": spec.help, "range": spec.guide,
            "unit": spec.unit, "options": [o for o in spec.options if o[0] != ""],
            "unlock": spec.unlock_round,
            "in_game": get_module(g["preset"]).enables(spec.code),
            "open_now": spec.code in open_now,
            "does": entry.get("does", ""), "tradeoff": " ".join(
                filter(None, (entry.get("tradeoff"), notes.get(spec.code)))),
            "watch": entry.get("watch", ""), "mistake": entry.get("mistake", ""),
            "related": [(c, REGISTRY[c].name, handbook_anchor(c))
                        for c in entry.get("related", []) if c in REGISTRY and c not in hidden],
            "guide": guide,
            "impact": hb.impact(spec.code, db.profit_scoring(con)),
        })
    projects = {spec["decision"]: {
        "capex": spec["capex"], "months": spec["lead"],
        "running": spec["ongoing"], "odds": spec["p"]}
        for spec in PROJECTS.values()}
    facts = {
        "7.2": ("Supplier", ["Unit cost", "Quality", "Lead time", "Minimum order"],
                [(s["name"], f"{float(s['cost_index']):.0%} of baseline",
                  f"{float(s['quality_index']):.0%}",
                  f"{int(s['lead_time_days'])} days", f"{int(s['moq_units']):,} units")
                 for s in params.suppliers]),
        "8.3": ("Courier", ["Cost per order", "Delivered first time", "Days",
                            "Rural reach", "COD cash reaches you"],
                [(c["name"], f"PKR {float(c['cost_per_order']):,.0f}",
                  f"{float(c['success_rate']):.1%}", f"{float(c['avg_days']):.1f}",
                  f"{float(c['rural_reach']):.0%}", f"{int(c['cod_remit_days'])} days")
                 for c in params.couriers]),
        "9.3": ("Gateway", ["Payments that succeed"],
                [(f"Gateway {k}", f"{v:.0%}") for k, v in GATEWAY_SUCCESS.items()]),
    }
    # The live tables the scorecard pages used to carry, beside the decision
    # each one belongs to.
    ops, cust = operations_guide(con), customer_guide(con)
    facts["9.2"] = ("Discount for paying online", ["Orders on cash on delivery",
                                                   "Of those, refused", "Refused, of all orders"],
                    [(f"{r['incentive']:.0%}", f"{r['cod']:.0%}", f"{r['rto']:.1%}",
                      f"{r['refused']:.1%}") for r in ops["refused"]])
    facts["3.1"] = ("How a customer was won", ["Lost each month", "Average life"],
                    [(c["name"], f"{c['churn']:.1%}", f"{c['months']:.0f} months")
                     for c in cust["channels"]])
    facts["6.1"] = ("Segment", ["Repeat orders, against the average"],
                    [(name, f"x{r:.2f}") for name, r in cust["segments"]])
    facts["8.5"] = ("Packaging", ["Packaging score in your rating"],
                    [(k.title(), f"{v:.2f}") for k, v in cust["packaging"].items()])
    facts["10.1"] = ("", ["Tickets an agent answers a month", "Orders an agent covers",
                          "Cost an agent a month", "With AI customer service"],
                     [("", f"{cust['agent_capacity']:,.0f}", f"{cust['orders_per_agent']:,.0f}",
                       f"PKR {cust['agent_cost']:,.0f}", f"x{cust['ai_cs']:g} capacity")])
    base = params["payroll_base"] + params["warehouse_fixed_cost"]
    facts["10.5"] = ("Choice", ["Payroll and warehouse a month", "Service, out of 100"],
                     [(operating.NAMES[m],
                       f"PKR {base * operating.overhead_factor(m, params):,.0f}",
                       f"{operating.service_score(m, params) * 100:.0f}")
                      for m in operating.MODELS])
    fee = params["supplier_return_fee"]
    facts["7.6"] = ("", ["Supplier keeps", "Back to you in cash", "Holding stock a month",
                         f"Cover past {params['inventory_obsolescence_rounds']:g} months"],
                    [("", f"{fee:.0%} of its cost", f"{1 - fee:.0%} of its cost",
                      f"{params['inventory_holding_rate']:.1%} of its value",
                      "10% of the excess written down a month")])
    facts["10.4"] = ("Returns policy", ["Returns, against the usual rate"],
                     [(label, f"x{m:.2f}") for label, m in ops["policies"]])
    for code, pr in projects.items():
        facts[code] = ("", ["Build cost", "Build time", "Running cost a month",
                            "Chance it works"],
                       [("", f"PKR {pr['capex']:,.0f}",
                         f"{pr['months']} month{'s' if pr['months'] != 1 else ''}",
                         f"PKR {pr['running']:,.0f}", f"{pr['odds']:.0%}")])
    return {"groups": groups, "intros": hb.GROUP_INTROS, "facts": facts,
            "preset": g["preset"], "round": g["round"]}


def monthly_catalogue(con, team_id: str, current: dict) -> list[dict]:
    """The team's shelf as it stands this month: price, sourcing, cost, margin.

    Founding set the opening shelf; each month the team may re-price a line or
    move it between local and imported. What is shown is what would be charged
    if the team submitted now.
    """
    params = load_params(con)
    record = db.founding(con, team_id)
    world = db.load_world(con)
    grid = current.get("1.1") or {}
    # Rules v2: a line the team does not touch this month keeps last month's
    # price, discount and sourcing, so that is what the grid starts from.
    g_ = db.game(con)
    rnd = g_["open_round"] or (g_["round"] + 1)
    carried = standing_values(con, team_id, rnd).get("1.1") or {}

    if record is not None:
        f = founding_from_dict(record["config"], params)
        active, tier = f.assortment, f.tier
        # Once trading, the range is the one the team sells now: founded, plus
        # products added and less those dropped (decision 1.3).
        if world is not None and team_id in world.teams and world.teams[team_id].active_skus:
            active = list(world.teams[team_id].active_skus)
    elif world is not None and team_id in world.teams:
        active, tier, f = world.teams[team_id].active_skus, "mainstream", None
    else:
        # A going-concern game, or a team that never opened the setup form.
        # The shelf is the catalogue at the middle tier - the same position the
        # engine gives a team that decided nothing.
        active, tier, f = [sku["code"] for sku in params.skus], "mainstream", None

    supplier = float(next(sp for sp in params.suppliers
                          if sp["code"] == "B")["cost_index"])
    # Last month's result for each line, beside the price that produced it -
    # unless that month's sales by product are hidden from the teams.
    team = world.teams.get(team_id) if world is not None else None
    last = {r["code"]: r for r in ((team.history[-1].get("products") or [])
                                   if team is not None and team.history
                                   and "products" not in db.hidden_sections(
                                       con, len(team.history)) else [])}
    view = last_price_view(team)
    rows = []
    for code in active:
        sku = params.sku(code)
        founded = founding_mod.sourcing_of(f, code) if f else "mixed"
        cell, held = grid.get(code) or {}, carried.get(code) or {}
        sourcing = cell.get("sourcing") or held.get("sourcing") or founded
        cost = founding_mod.unit_cost(sku, sourcing, tier, params, supplier)
        standing = float(held.get("price") or ((f.prices or {}).get(code) if f else None)
                         or founding_mod.reference_price(sku, tier))
        price = float(cell.get("price") or standing)
        discount = float(cell["discount"] if cell.get("discount") is not None
                         else held.get("discount") or 0.0)
        net = price * (1 - discount)
        rows.append({
            "code": code, "name": sku["name"], "category": sku["category"],
            "sourcing": sourcing, "cost": cost, "price": price,
            "discount": discount, "net": net,
            "weight": float(sku["revenue_weight"]),
            "standing": standing,
            "reference": founding_mod.reference_price(sku, tier),
            # What shoppers thought fair for this store last month (price memory).
            "fair": view and float(sku["list_price"]) * view["fair"],
            "cost_local": founding_mod.unit_cost(sku, "local", tier, params, supplier),
            "cost_import": founding_mod.unit_cost(sku, "import", tier, params, supplier),
            "cost_mixed": founding_mod.unit_cost(sku, "mixed", tier, params, supplier),
            "margin": (net - cost) / net if net > 0 else 0.0,
            "changed": code in grid,
            "last": last.get(code),
        })
    # Grouped by category so the grid reads like a range review rather than a
    # SKU dump; within a category the biggest sellers come first.
    rows.sort(key=lambda r: (r["category"], -r["weight"], r["name"]))
    return rows


def shelf_totals(rows: list[dict]) -> dict:
    """What the shelf adds up to, weighted by each line's share of volume."""
    weight = sum(r["weight"] for r in rows) or 1.0
    net = sum(r["net"] * r["weight"] for r in rows)
    cost = sum(r["cost"] * r["weight"] for r in rows)
    return {
        "lines": len(rows),
        "avg_price": sum(r["price"] * r["weight"] for r in rows) / weight,
        "avg_net": net / weight,
        "avg_cost": cost / weight,
        "discount": sum(r["discount"] * r["weight"] for r in rows) / weight,
        "gross_margin": (net - cost) / net if net > 0 else 0.0,
    }


def range_rows(con, team_id: str, current: dict) -> dict | None:
    """The range-change tile: what the team sells, what it has ordered, and
    what else the catalogue offers, with what each would cost."""
    world = db.load_world(con)
    if world is None or team_id not in world.teams:
        return None
    params = load_params(con)
    team = world.teams[team_id]
    value = current.get(assortment.DECISION) or {}
    add, drop = assortment.changes(value)
    last = team.history[-1] if team.history else {}
    hidden = db.hidden_sections(con, len(team.history)) if team.history else set()
    sold = {r["code"]: r for r in last.get("products") or []} if "products" not in hidden else {}
    stock = {r["code"]: r for r in last.get("stock") or []} if "stock" not in hidden else {}
    record = db.founding(con, team_id)
    f = founding_from_dict(record["config"], params) if record else None
    tier = f.tier if f else "mainstream"
    base = float(next(sp for sp in params.suppliers if sp["code"] == "B")["cost_index"])
    pending = dict(getattr(team, "pending_lines", None) or {})
    in_range = [{
        "code": c, "name": params.sku(c)["name"], "category": params.sku(c)["category"],
        "units": (sold.get(c) or {}).get("units", 0.0),
        "sales_share": (sold.get(c) or {}).get("sales_share", 0.0),
        "cm": (sold.get(c) or {}).get("cm", 0.0),
        "stock": (stock.get(c) or {}).get("close", 0.0),
        "drop": c in drop} for c in team.active_skus]
    from .. import mix
    pools = bool(getattr(team, "basket_factor", None))
    weights = mix.expected_shares([s["code"] for s in params.skus], params, pools)
    held = list(team.active_skus) + list(pending)
    month = assortment.expected_units(team, params)
    others = []
    for sku in params.skus:
        c = sku["code"]
        if c in team.active_skus or c in pending:
            continue
        how = founding_mod.sourcing_of(f, c) if f else "mixed"
        cost = founding_mod.unit_cost(sku, how, tier, params, base)
        units = month * mix.expected_shares(held + [c], params, pools, team.shopper_budget)[c]
        others.append({
            "code": c, "name": sku["name"], "category": sku["category"],
            "price": founding_mod.reference_price(sku, tier), "cost": cost,
            "units": units, "order_cost": units * cost, "add": c in add})
    others.sort(key=lambda r: (r["category"], -weights[r["code"]]))
    return {"in_range": in_range, "others": others,
            "pending": [{"code": c, "name": params.sku(c)["name"], "month": m}
                        for c, m in sorted(pending.items(), key=lambda kv: kv[1])],
            "size": len(team.active_skus) + len(pending),
            "min": assortment.MIN_RANGE, "max": assortment.MAX_RANGE,
            "fee": params["range_restocking_fee"]}


def validate_range(con, team_id: str, value) -> str | None:
    """A range change the team's range can take."""
    rows = range_rows(con, team_id, {})
    if not rows or not value:
        return None
    add, drop = assortment.changes(value)
    have = {r["code"] for r in rows["in_range"]}
    offer = {r["code"] for r in rows["others"]}
    if any(c not in have for c in drop):
        return "Range changes: you can only drop a product you sell now."
    if any(c not in offer for c in add):
        return "Range changes: that product is already in your range or on order."
    after = rows["size"] - len(drop) + len(add)
    if not rows["min"] <= after <= rows["max"]:
        return (f"Range changes: your range would be {after} products; it must stay "
                f"between {rows['min']} and {rows['max']}.")
    return None


def purchase_rows(con, team_id: str, current: dict, standing: dict | None = None) -> dict:
    """The stock tile: each product's closing stock and cover beside what to buy.

    A team buys in total - split by the engine across products by what sold -
    or product by product. Closing stock, cover and stock on order come from
    last month's record, the same figures as Stock by product in the report.
    """
    from .. import mix
    params = load_params(con)
    shelf = monthly_catalogue(con, team_id, current)
    world = detailed_world(con)
    team = world.teams.get(team_id) if world is not None else None
    last = team.history[-1] if team is not None and team.history else {}
    # Stock by product is shown only when that month's report shows it.
    hidden = db.hidden_sections(con, len(team.history)) if last else set()
    stock = {r["code"]: r for r in last.get("stock") or []} if "stock" not in hidden else {}

    code = str(current.get("7.2") or (standing or {}).get("7.2") or "B")
    supplier = next((sp for sp in params.suppliers if sp["code"] == code),
                    next(sp for sp in params.suppliers if sp["code"] == "B"))
    base = float(next(sp for sp in params.suppliers if sp["code"] == "B")["cost_index"])
    index = float(supplier["cost_index"]) / base

    value = current.get(PURCHASE)
    chosen = value if isinstance(value, dict) else {}
    back = current.get(RETURN_DECISION) if isinstance(current.get(RETURN_DECISION), dict) else {}
    rows = []
    for line in shelf:
        held = stock.get(line["code"])
        cover, tone = mix.cover_state(held) if held else ("", "")
        rows.append({
            "code": line["code"], "name": line["name"], "category": line["category"],
            "cost": line["cost"] * index,
            "sold": held["sold"] if held else None,
            "missed": max(0.0, held.get("wanted", held["sold"]) - held["sold"]) if held else 0.0,
            "close": held["close"] if held else None,
            "cover": cover, "tone": tone,
            "on_order": held["on_order"] if held else 0.0,
            "lands": held.get("next_arrival") if held else None,
            "buy": chosen.get(line["code"]),
            "ret": back.get(line["code"]),
        })
    entered = sum(float(u) for u in chosen.values())
    return {
        "rows": rows, "mode": "lines" if chosen else "total",
        "total": None if chosen or value in (None, "") else float(value),
        "entered": entered,
        "cost": sum(float(chosen.get(r["code"]) or 0) * r["cost"] for r in rows),
        "supplier": supplier["name"], "moq": float(supplier["moq_units"]),
        "month": len(team.history) if team is not None else 0,
        "has_stock": bool(stock),
        "return_fee": params["supplier_return_fee"],
        # Stock of products outside the range: counted in units in stock,
        # never sellable.
        "outside": sum(r["close"] for code, r in stock.items()
                       if code not in {line["code"] for line in shelf}),
    }


BUNDLE_UNITS = 3          # a bundle is a three-pack of one product


def bundle_rows(con, team_id: str, current: dict) -> list[dict]:
    """The pack a team can build from each line it sells.

    COGS is three units landed; the reference is three singles at today's
    price. What the team charges against that reference is the pack saving.
    """
    shelf = monthly_catalogue(con, team_id, current)
    chosen = current.get("1.2") or {}
    if isinstance(chosen, list):        # records written before packs were priced
        chosen = {code: {} for code in chosen}
    rows = []
    for line in shelf:
        cost = line["cost"] * BUNDLE_UNITS
        reference = line["net"] * BUNDLE_UNITS
        cell = chosen.get(line["code"])
        price = float((cell or {}).get("price") or round(reference * 0.9))
        rows.append({
            "code": line["code"],
            "name": f"{line['name']} · {BUNDLE_UNITS}-pack",
            "cost": cost, "reference": reference, "price": price,
            "saving": (reference - price) / reference if reference else 0.0,
            "margin": (price - cost) / price if price > 0 else 0.0,
            "offered": line["code"] in chosen,
        })
    return rows


def decision_summary(spec, value, catalogue_rows=None) -> str:
    """One line describing where a decision stands, for the tile face."""
    if value is None or value == "" or value == [] or value == {}:
        return ""
    if spec.kind == "grid":
        changed = len(value)
        return f"{changed} line{'' if changed == 1 else 's'} changed"
    if spec.kind == "bundles":
        offered = len(value)
        return f"{offered} pack{'' if offered == 1 else 's'} offered"
    if spec.kind == "shares":
        return " · ".join(f"{k} {v * 100:.0f}%" for k, v in value.items())
    if spec.kind == "campaigns":
        return campaign_summary(value)
    if spec.code == "12.1":
        # Named, two studies of five fit on a tile face and the rest becomes an
        # ellipsis. A count says the same thing and leaves room for the help.
        n = len(value)
        return f"{n} stud{'y' if n == 1 else 'ies'} commissioned"
    if spec.kind == "multi":
        names = {r["value"]: r["label"] for r in (catalogue_rows or [])}
        picked = [names.get(v, v) for v in value]
        if not picked:
            return ""
        head = ", ".join(picked[:2])
        return head + (f" +{len(picked) - 2} more" if len(picked) > 2 else "")
    if spec.kind == "pct":
        return f"{float(value) * 100:,.4g}%"
    if spec.kind == "curr":
        return f"PKR {float(value):,.0f}"
    if spec.kind == "range":
        add, drop = assortment.changes(value)
        bits = ([f"{len(add)} added"] if add else []) + ([f"{len(drop)} dropped"] if drop else [])
        return ", ".join(bits)
    if spec.code == PURCHASE and isinstance(value, dict):
        total = sum(float(u) for u in value.values())
        lines = sum(1 for u in value.values() if float(u) > 0)
        return (f"{total:,.0f} units, product by product "
                f"({lines} product{'' if lines == 1 else 's'})")
    if spec.code == RETURN_DECISION and isinstance(value, dict):
        total = sum(float(u) for u in value.values())
        lines = sum(1 for u in value.values() if float(u) > 0)
        return f"{total:,.0f} units going back ({lines} product{'' if lines == 1 else 's'})"
    if spec.kind == "num":
        return f"{float(value):,.4g}{' ' + spec.unit if spec.unit else ''}"
    if spec.kind == "select":
        if isinstance(value, bool):
            return "Yes" if value else "No"
        labels = {o[0]: o[1] for o in spec.options}
        labels.update({r["value"]: r["label"] for r in (catalogue_rows or [])})
        return labels.get(str(value), str(value))
    if spec.kind == "text":
        text = str(value)
        return text[:44] + ("…" if len(text) > 44 else "")
    return str(value)


def params_sku_price(code: str) -> float:
    """The catalogue reference for one product, for validating a typed price."""
    global _SKU_PRICES
    if _SKU_PRICES is None:
        _SKU_PRICES = {s["code"]: float(s["list_price"]) for s in P.load().skus}
    return _SKU_PRICES.get(code, 0.0)


_SKU_PRICES: dict[str, float] | None = None


OFF_RANGE = "off_range"


def off_range_stock(con) -> dict:
    """Stock each team holds of products outside its range, and its refund.

    Every founded team in a game that started before the launch order received
    the going-concern template's opening order, which carried the default
    catalogue's products whatever range the team chose. Those it does not sell
    can never sell. The refund is what the order charged for them: catalogue
    cost at the standard supplier, the price every team paid.
    """
    world = db.load_world(con)
    g = db.game(con)
    nxt = g["round"] + 1
    if world is None:
        return {"teams": [], "round": nxt, "scheduled": {}}
    params = load_params(con)
    base = next(sp for sp in params.suppliers if sp["code"] == "B")
    names = team_labels(con, list(world.teams))
    teams = []
    for tid, team in sorted(world.teams.items()):
        rng = set(team.active_skus or [])
        lines = []
        for code, units in sorted(team.inventory.items()):
            if code in rng or units < 0.5:
                continue
            sku = params.sku(code)
            refund = (units * float(sku["unit_cost"]) * float(base["cost_index"])
                      * params["cogs_scale"])
            lines.append({"sku": code, "name": sku["name"], "units": units,
                          "refund": refund})
        if lines:
            teams.append({"team_id": tid, "name": names.get(tid, tid), "lines": lines,
                          "units": sum(l["units"] for l in lines),
                          "refund": sum(l["refund"] for l in lines)})
    return {"teams": teams, "round": nxt,
            "scheduled": db.stock_returns(con, nxt, OFF_RANGE)}


def schedule_off_range_returns(con, actor: str = "admin") -> dict:
    """Send every team's off-range stock back for a full refund next month."""
    held = off_range_stock(con)
    rows = [{"team_id": t["team_id"], "sku": l["sku"], "units": l["units"],
             "refund": l["refund"], "fee": 0.0}
            for t in held["teams"] for l in t["lines"]]
    if rows:
        db.schedule_returns(con, held["round"], rows, OFF_RANGE, actor)
    return held


def window_overrides(con, round_: int) -> dict:
    """The instructor's decision windows for a month, as the engine reads them.

    A window closed for the month makes that lever run on its default, whatever
    a team saved before it closed; one opened early runs it before its usual
    month. Without this the windows only hid or showed a tile on the form.
    """
    return {code: ({"enabled": True, "unlock_round": 1} if is_open else {"enabled": False})
            for code, is_open in db.windows(con, round_).items()}


def first_world(con, params, g):
    """The world as it stands before month 1: every team as it was set up."""
    world = bootstrap.new_world(
        params, run_id=g["name"],
        ai_competitors=g["ai_competitors"], ai_aggression=g["ai_aggression"],
        category_pools=db.category_pools(con, 1),
        positioning_rules=db.positioning_rules(con),
        engine_repairs=db.engine_repairs(con),
        cod_rules=db.cod_rules(con))
    if g["start_mode"] == "founding":
        apply_foundings(con, world, params)
    else:
        name_teams(con, world)
    return world


def detailed_world(con, round_: int | None = None):
    """The saved world, with stock and cash detail for every month.

    Months recorded before the engine kept that detail get it rebuilt from
    the month-end worlds saved beside them (see ecomsim.backfill). Month 1
    also needs the world before it, rebuilt from the set-up; that is used only
    if it reproduces month 1's cash exactly, so a rebuild is never a guess.
    """
    from .. import backfill
    world = db.load_world(con, round_)
    if world is None:
        return None
    gaps = sorted({int(h.get("round", i + 1)) for t in world.teams.values()
                   for i, h in enumerate(t.history)
                   if not h.get("stock") or not h.get("cash_flow")})
    if not gaps:
        return world
    params = load_params(con)
    saved = {m: db.load_world(con, m) for m in sorted(set(gaps) | {m - 1 for m in gaps})
             if m >= 1}
    if 1 in gaps and saved.get(1) is not None:
        start = first_world(con, params, db.game(con))
        if _opens_month_one(start, saved[1], params):
            saved[0] = start
    backfill.fill(world, saved, params, {m: db.submissions(con, m) for m in gaps})
    return world


def _opens_month_one(start, after, params) -> bool:
    """Whether a rebuilt starting world leads to month 1 as it was recorded.

    Month 1's receipts, worked back from the opening cash, must equal what
    customers and couriers owed at the start, plus month 1's net revenue, less
    what they still owed at the end: every sale is paid or still owed.
    """
    from .. import backfill
    for tid, team in after.teams.items():
        before = start.teams.get(tid)
        if before is None or not team.history:
            return False
        h = team.history[0]
        got = backfill.cash(before, team, h, 1)["receipts"]
        want = (sum(before.receivables.values()) + h["pnl"]["net_revenue"]
                - sum(team.receivables.values()))
        if abs(got - want) > max(1.0, 1e-7 * abs(want)):
            return False
        lines = backfill.stock(before, team, h, params, {}, 1)
        if any(before.inventory.get(r["code"], 0.0) + r["received"] - r["close"] < -0.5
               for r in lines):
            return False
    return True


def process_round(con, actor: str = "admin", out_dir=None) -> dict:
    """Run the next round and persist everything needed to replay or roll back."""
    g = db.game(con)
    params = load_params(con)
    nxt = g["round"] + 1

    world = db.load_world(con)
    if world is None:
        world = first_world(con, params, g)

    submitted, n_submitted, how = _prepare_month(con, world, g, nxt)
    run_round(world, params, submitted, **how)

    db.save_round(con, nxt, world, params.config_hash())
    db.set_game(con, round=nxt, open_round=None)
    with con:
        db.log(con, actor, "round.run",
               f"r{nxt}: {n_submitted}/{len(world.teams)} submitted")

    if out_dir is not None:
        for team in world.teams.values():
            card = (scoring.final_score(team, params, world.teams, db.memo_rejected(con))
                    if nxt >= 2 else None)
            report.render(team, nxt, out_dir / f"round_{nxt}", card)
        console.render(world, params, out_dir / f"round_{nxt}")

    return {"round": nxt, "submitted": n_submitted, "teams": len(world.teams)}


def _set_rules(con, world, month: int) -> None:
    """Switch the world to the rules this game plays `month` on."""
    world.rules_from = db.rules_from(con)
    world.range_changes = db.range_changes(con)
    world.scaled_purchases = db.scaled_purchases(con)
    world.fair_pricing = db.fair_pricing(con, month)
    world.loans = db.loans(con, month)
    world.full_costs = db.full_costs(con, month)
    world.affiliates = db.affiliates(con, month)
    world.supplier_returns = db.supplier_returns(con, month)
    world.category_pools = db.category_pools(con, month)
    world.positioning_rules = world.category_pools and db.positioning_rules(con)
    world.engine_repairs = db.engine_repairs(con)
    world.cod_rules = db.cod_rules(con)


def _prepare_month(con, world, g, nxt: int) -> tuple[dict, int, dict]:
    """Everything set on the world before the engine runs month `nxt`, and
    what the engine is given: the decisions, how many teams submitted, and
    run_round's other arguments. Shared by process_round and replay_month, so
    a rebuilt month is set up exactly as the month was. Reads the database;
    writes nothing to it."""
    submitted = db.submissions(con, nxt)
    n_submitted = len(submitted)   # before standing campaigns are carried in
    _set_rules(con, world, nxt)
    if nxt < world.rules_from:
        # Rules v1: only campaigns carry; every other lever left blank runs
        # on its default, as the months already played did.
        for team_id in world.teams:
            _carry_campaigns(con, submitted, team_id, nxt)
    else:
        _seed_standing(con, world, g["preset"], nxt)
    for team_id, plan in db.stock_returns(con, nxt).items():
        if team_id in world.teams:
            world.teams[team_id].stock_returns = plan
    _refund_withdrawn(con, world)
    return submitted, n_submitted, {
        "preset": g["preset"],
        "decision_overrides": window_overrides(con, nxt),
        "open_codes": [s.code for s in form_decisions(con, nxt)]}


# --- How the market's orders were shared (ecomsim.allocation) -------------------------

def replay_month(con, month: int, params=None, labels=None) -> tuple[dict, tuple[bool, str]] | None:
    """Month `month` run again from the saved world at the end of the month
    before, set up as process_round set it up: its allocation record, and
    whether the rebuild matches the month as recorded (orders, demand and
    visitors, team by team). Nothing is saved."""
    import copy
    from .. import allocation
    from ..modules.m04_capability import WITHDRAWN
    g = db.game(con)
    if month < 1 or month > (g["round"] or 0):
        return None
    params = params or load_params(con)
    if month == 1:
        world = first_world(con, params, g)
    else:
        world = db.load_world(con, month - 1)
        if world is None:
            return None
    after = db.load_world(con, month)
    world = copy.deepcopy(world)
    # A withdrawn lever's refund is paid once, in the month it was paid; a
    # month rebuilt from before that must not pay it again.
    before = set(getattr(world, "withdrawn_refunded", None) or ())
    if not set(getattr(after, "withdrawn_refunded", None) or ()) - before:
        world.withdrawn_refunded = frozenset(before | set(WITHDRAWN))
    submitted, _, how = _prepare_month(con, world, g, month)
    ctx = run_round(world, params, submitted, **how)
    record = allocation.capture(world, params, ctx)
    for tid, x in record["teams"].items():
        h = _recorded(after, tid, month)
        x["recorded_orders"] = float(h.get("orders", 0.0) or 0.0) if h else None
    return record, _matches(record, after, month, labels or {})


def _recorded(after, tid: str, month: int) -> dict | None:
    team = after.teams.get(tid) if after is not None else None
    return next((r for r in (team.history if team else [])
                 if int(r.get("round", 0)) == month), None)


def _matches(record: dict, after, month: int, labels: dict) -> tuple[bool, str]:
    """Whether a rebuilt month gave each team the orders, demand and visitors
    recorded when the month was played: on its own store first, then on the
    marketplace (4.1), which was rebuilt in a game already under way."""
    if after is None:
        return False, "No saved record to compare"
    from ..allocation import marketplace_shipped as mp_shipped
    worst, who, mp_gap = 0.0, "", 0.0
    for tid, x in record["teams"].items():
        h = _recorded(after, tid, month)
        if h is None:
            return False, f"{labels.get(tid, tid)} has no record for month {month}"
        mp = h.get("marketplace") or {}
        served = float(mp.get("new_orders", 0.0) or 0.0) + float(mp.get("repeat_orders", 0.0) or 0.0)
        own_sessions = float(h.get("sessions", 0.0) or 0.0) - float(mp.get("sessions", 0.0) or 0.0)
        for key, got, want in (
                ("orders", x["orders"] - mp_shipped(x), float(h.get("orders", 0.0) or 0.0) - served),
                ("demand", x["potential"], float(h.get("potential", 0.0) or 0.0)),
                ("visitors", x["own_sessions"], own_sessions)):
            gap = abs(got - want) / max(abs(want), 1.0)
            if gap > worst:
                worst, who = gap, f"{labels.get(tid, tid)}, {key}"
        mp_gap += abs(mp_shipped(x) - served)
    if worst <= 1e-6 and mp_gap <= 0.5:
        return True, "Yes"
    if worst <= 1e-6:
        return False, (f"On the store, yes. The marketplace orders here ({mp_gap:,.0f} in all) "
                       "were not in the month as played: the marketplace changed after it")
    start = "Month 1 is rebuilt from the game's set-up. " if month == 1 else ""
    return False, (f"{start}No: off by up to {worst:.1%} ({who}); the engine changed after this "
                   "month, so these are today's engine's reading of it")


def allocation_months(con, upto: int | None = None) -> tuple[list[dict], dict]:
    """Every month played (to `upto`), rebuilt: the records and the checks."""
    g = db.game(con)
    last = min(upto or g["round"] or 0, g["round"] or 0)
    params = load_params(con)
    labels = team_labels(con)
    months, checks = [], {}
    for m in range(1, last + 1):
        got = replay_month(con, m, params, labels)
        if got is None:
            continue
        record, check = got
        months.append(record)
        checks[m] = check
    return months, checks


def allocation_workbook(con, upto: int | None = None) -> tuple[bytes, str] | None:
    """The allocation workbook for the game so far, and its file name."""
    from .. import allocation
    months, checks = allocation_months(con, upto)
    if not months:
        return None
    labels = team_labels(con, sorted({t for m in months for t in m["teams"]}))

    def describe(code, value):
        spec = REGISTRY.get(code)
        if spec is None or value is None or value == "":
            return ""
        try:
            return decision_summary(spec, value) or ""
        except (TypeError, ValueError, AttributeError):
            return str(value)

    g = db.game(con)
    data = allocation.build(months, labels, describe, checks, game=g["name"] or "")
    last = months[-1]["market"]["month"]
    return data, f"order_allocation_months_1-{last}.xlsx"


def _refund_withdrawn(con, world) -> None:
    """Pay back, once, what each team spent on a lever since withdrawn
    (m04_capability.WITHDRAWN): its build costs and the running costs it was
    charged. Paid in cash by M15 in the month about to run."""
    from ..modules.m04_capability import WITHDRAWN
    todo = WITHDRAWN - set(getattr(world, "withdrawn_refunded", None) or ())
    if not todo:
        return
    for team_id, refund in withdrawn_refunds(con, world.round, todo).items():
        if team_id in world.teams:
            world.teams[team_id].tech_refund = refund
    world.withdrawn_refunded = frozenset(set(world.withdrawn_refunded) | todo)


# --- Technology projects (11.1-11.5) ------------------------------------------------

def project_timeline(con, upto: int | None = None) -> dict[str, list[dict]]:
    """Every team's technology builds, read from the world saved at the end of
    each month: when each started, what it cost and how it ended.

    A failed build left no trace a team could see - its cost was gone and the
    module simply never arrived - so a team ticked it again and paid again.
    {team_id: [{"code", "name", "decision", "started", "completes", "capex",
    "outcome": "building" | "live" | "failed" | "withdrawn", "month",
    "refunded"}]}, "month" being when it went live, failed or was withdrawn and
    "refunded" the month a withdrawn lever's cost came back (else None).
    """
    from ..modules.m04_capability import PROJECTS
    upto = db.game(con)["round"] if upto is None else upto
    builds: dict[tuple, dict] = {}
    refunded: dict[str, int] = {}
    for m in range(1, (upto or 0) + 1):
        world = db.load_world(con, m)
        if world is None:
            continue
        for code in getattr(world, "withdrawn_refunded", None) or ():
            refunded.setdefault(code, m)
        for tid, team in world.teams.items():
            running = {(p["code"], p["started"]) for p in team.projects}
            for p in team.projects:
                builds.setdefault((tid, p["code"], p["started"]), {
                    "code": p["code"], "decision": PROJECTS[p["code"]]["decision"],
                    "name": REGISTRY[PROJECTS[p["code"]]["decision"]].name,
                    "started": p["started"], "completes": p["completes"],
                    "capex": float(p["capex"]), "outcome": "building", "month": None,
                    "refunded": None})
            for (t, code, started), b in builds.items():
                if t != tid:
                    continue
                if b["outcome"] == "building" and (code, started) not in running:
                    if b["completes"] <= m:
                        b["outcome"] = "live" if code in team.capabilities else "failed"
                    else:
                        b["outcome"] = "withdrawn"
                    b["month"] = m
                elif b["outcome"] == "live" and code not in team.capabilities:
                    b["outcome"], b["month"] = "withdrawn", m
    out: dict[str, list[dict]] = {}
    for (tid, _, _), b in sorted(builds.items(), key=lambda kv: (kv[0][0], kv[1]["started"],
                                                                  kv[1]["decision"])):
        if b["code"] in refunded and refunded[b["code"]] >= b["started"]:
            b["refunded"] = refunded[b["code"]]
        out.setdefault(tid, []).append(b)
    return out


def withdrawn_refunds(con, upto: int, codes) -> dict[str, dict]:
    """What each team paid for the withdrawn levers `codes` up to month
    `upto`: every build's cost, and the running cost of each month it was live."""
    from ..modules.m04_capability import PROJECTS
    builds = project_timeline(con, upto)
    running: dict[str, float] = {}
    for m in range(1, (upto or 0) + 1):
        world = db.load_world(con, m)
        for tid, team in (world.teams.items() if world else ()):
            for code in codes:
                if code in team.capabilities:
                    running[tid] = running.get(tid, 0.0) + float(PROJECTS[code]["ongoing"])
    out = {}
    for tid in set(builds) | set(running):
        capex = sum(b["capex"] for b in builds.get(tid, []) if b["code"] in codes)
        ran = running.get(tid, 0.0)
        if capex + ran > 0:
            names = ", ".join(sorted({REGISTRY[PROJECTS[c]["decision"]].name.lower()
                                      for c in codes}))
            out[tid] = {"amount": capex + ran, "capex": capex, "running": ran,
                        "what": f"{names[0].upper() + names[1:]} withdrawn from the game"}
    return out


def ai_status(con, team_id: str) -> dict[str, str]:
    """One line per technology decision for the form: what the team owns, what
    is building, what failed - and what Yes would do now."""
    from ..modules.m04_capability import PROJECTS, WITHDRAWN
    game = db.game(con)
    nxt = (game["round"] or 0) + 1
    mine = project_timeline(con).get(team_id, [])
    pkr = lambda v: f"PKR {v:,.0f}"
    out = {}
    for code, spec in PROJECTS.items():
        if code in WITHDRAWN:
            continue
        builds = [b for b in mine if b["code"] == code]
        offer = (f"Yes builds it: {pkr(spec['capex'])} paid now, ready in month "
                 f"{nxt + spec['lead']} if it works ({spec['p']:.0%} chance), then "
                 f"{pkr(spec['ongoing'])} a month.")
        last = builds[-1] if builds else None
        if last and last["outcome"] == "live":
            text = (f"Yours: live since month {last['month']}, costing "
                    f"{pkr(spec['ongoing'])} a month. Yes or No changes nothing.")
        elif last and last["outcome"] == "building":
            text = (f"Building: started month {last['started']} ({pkr(last['capex'])} paid), "
                    f"ready in month {last['completes']} if it works ({spec['p']:.0%} chance).")
        elif last and last["outcome"] == "failed":
            lost = sum(b["capex"] for b in builds if b["outcome"] == "failed")
            text = (f"Failed in month {last['month']}: the build did not work and its "
                    f"{pkr(last['capex'])} is not refunded"
                    + (f" ({pkr(lost)} lost on failed builds in all)" if lost > last["capex"] else "")
                    + f". A new attempt is a new build. {offer}")
        else:
            text = offer
        out[spec["decision"]] = text
    return out


def _seed_standing(con, world, preset: str, nxt: int) -> None:
    """The first rules-v2 month of a game already under way: carry forward
    what actually ran last month - last month's submission, campaigns carried
    as they were, every other lever it left blank on its default."""
    from ..engine import NOT_CARRIED
    if nxt <= 1:
        return
    resolver = Resolver(preset=preset, round_=nxt - 1)
    for team_id, team in world.teams.items():
        if getattr(team, "standing", None):
            continue
        last = dict(db.submission(con, nxt - 1, team_id) or {})
        holder = {team_id: last}
        _carry_campaigns(con, holder, team_id, nxt - 1)
        ran = resolver.resolve(holder[team_id])
        team.standing = {k: v for k, v in ran.items() if k not in NOT_CARRIED}


def standing_values(con, team_id: str, round_: int) -> dict:
    """What each lever will run on this month if the team leaves it alone.

    Under rules v2 that is last month's setting; before, the default. The
    form shows it, and a "keep" tick submits it as this month's decision.
    """
    from ..engine import NOT_CARRIED
    if round_ < db.rules_from(con):
        return {}
    world = db.load_world(con)
    team = world.teams.get(team_id) if world is not None else None
    if team is not None and getattr(team, "standing", None):
        return dict(team.standing)
    g = db.game(con)
    if round_ <= 1:
        # Month 1 runs on what the team chose at set-up.
        if not db.engine_repairs(con) or g["start_mode"] != "founding":
            return {}
        params, record = load_params(con), db.founding(con, team_id)
        f = founding_from_dict(record["config"] if record else {}, params)
        return {} if founding_mod.validate(f, params) else founding_mod.standing_choices(f)
    last = dict(db.submission(con, round_ - 1, team_id) or {})
    holder = {team_id: last}
    _carry_campaigns(con, holder, team_id, round_ - 1)
    ran = Resolver(preset=g["preset"], round_=round_ - 1).resolve(holder[team_id])
    return {k: v for k, v in ran.items() if k not in NOT_CARRIED}


def standing_campaigns(con, team_id: str, round_: int):
    """The campaign setup in force for `round_`: this month's if the team set
    one, otherwise the last one it set. None means it never has.

    Campaigns are a standing arrangement, the way an ads account is - they run
    until someone changes them. Resetting to broad stores an empty list, which
    is a setting too, so it carries forward as well.
    """
    for rnd in range(round_, 0, -1):
        value = (db.submission(con, rnd, team_id) or {}).get(targeting.DECISION)
        if value is not None:
            return value
    return None


def _carry_campaigns(con, submitted: dict, team_id: str, round_: int) -> None:
    if targeting.DECISION in submitted.get(team_id, {}):
        return
    standing = standing_campaigns(con, team_id, round_ - 1)
    if standing is not None:
        submitted.setdefault(team_id, {})[targeting.DECISION] = standing


# The five figures a team leads with. (label, key, format, up_is_good)
HEADLINE = [
    ("Net revenue", "revenue_net", "pkr", True),
    ("Contribution margin", "contribution_margin_pct", "pct", True),
    ("Cost per new customer", "cac_blended", "pkr", False),
    ("Repeat orders", "repeat_order_share", "pct", True),
    ("Cash", "cash_balance", "pkr", True),
]


def _fmt(value, kind: str) -> str:
    if value is None:
        return "—"
    if kind == "pkr":
        return (f"{value / 1e6:,.1f}M" if abs(value) >= 1e6
                else f"{value / 1e3:,.0f}k" if abs(value) >= 10_000
                else f"{value:,.0f}")
    if kind == "pct":
        return f"{value * 100:,.1f}%"
    return f"{value:,.0f}"


def funnel_now(con, team_id: str) -> dict | None:
    """Last month's funnel and stock, with the arithmetic, or None before trading."""
    from .. import funnel
    world = db.load_world(con)
    if world is None or team_id not in world.teams or not world.teams[team_id].history:
        return None
    team = world.teams[team_id]
    f = funnel.facts(team.history[-1], launch=funnel.from_scratch_launch(team, team.history[-1]))
    f["funnel_line"], f["stock_line"] = funnel.sentence(f)
    f["month"] = len(world.teams[team_id].history)
    return f


def headline_kpis(con, team_id: str) -> list[dict]:
    """The top row: where each figure is, which way it is going, and whether
    that direction is good news. A rising cost of acquisition is not green."""
    world = db.load_world(con)
    if world is None or team_id not in world.teams:
        return []
    history = world.teams[team_id].history
    if not history:
        return []
    out = []
    for label, key, kind, up_good in HEADLINE:
        series = [h.get(key) for h in history if h.get(key) is not None]
        now = series[-1] if series else None
        prev = series[-2] if len(series) > 1 else None
        delta = direction = None
        if now is not None and prev not in (None, 0):
            change = (now - prev) / abs(prev)
            delta = f"{change:+.1%}" if kind != "pct" else f"{(now - prev) * 100:+.1f}pp"
            rising = now > prev
            direction = "up" if rising == up_good else "dn"
            if abs(change) < 0.002:
                direction = "flat"
        out.append({"label": label, "value": _fmt(now, kind), "series": series,
                    "delta": delta, "direction": direction,
                    "rising_is_good": up_good})
    return out


def plan_meters(con, team_id: str) -> list[dict]:
    """What the team promised in Round 0, against what it has delivered.

    The founding plan is the most valuable thing a team writes and it has been
    invisible since the month it was written. Nothing here is shown unless the
    team actually committed to a number.
    """
    record = db.founding(con, team_id)
    world = db.load_world(con)
    if record is None or world is None or team_id not in world.teams:
        return []
    history = world.teams[team_id].history
    if not history:
        return []
    now = history[-1]
    f = founding_from_dict(record["config"], load_params(con))

    meters = []
    if f.target_repeat_share:
        meters.append(_meter("Repeat order share", now.get("repeat_order_share", 0.0),
                             f.target_repeat_share, 0.10, 0.40, "pct",
                             "You committed to %s by month 12."))
    if f.target_cac:
        meters.append(_meter("Cost per new customer", now.get("cac_blended", 0.0),
                             f.target_cac, 300.0, 1000.0, "pkr",
                             "You committed to PKR %s.", lower_is_better=True))
    return meters


def _meter(label, actual, target, lo, hi, kind, blurb, lower_is_better=False) -> dict:
    def place(v):
        return max(0.0, min(1.0, (v - lo) / (hi - lo))) * 100
    hit = actual <= target if lower_is_better else actual >= target
    return {
        "label": label, "actual": _fmt(actual, kind), "target": _fmt(target, kind),
        "blurb": blurb % _fmt(target, kind),
        "fill": place(actual), "mark": place(target), "hit": hit,
        "lo": _fmt(lo, kind), "hi": _fmt(hi, kind),
    }


def agenda(con, team_id: str) -> list[dict]:
    """What this team should deal with, in order of how much it costs to ignore.

    Everything here is read off the team's own state - nothing a team has not
    paid to see, and nothing invented to fill the list.
    """
    game = db.game(con)
    params = load_params(con)
    world = db.load_world(con)
    items: list[dict] = []
    rnd = game["open_round"]

    if world is not None and team_id in world.teams:
        team = world.teams[team_id]
        h = team.history[-1] if team.history else {}

        if team.in_administration:
            items.append({"title": "You are in administration",
                          "note": "Trading continues, but recovery is slow and expensive. "
                                  "Fix the cash position before anything else.",
                          "flag": "crit", "label": "Act now"})

        cover = h.get("weeks_cover")
        if cover is not None and cover < 2.5:
            items.append({"title": "Stock cover is thin",
                          "note": f"{cover:,.1f} weeks of cover. A good month will "
                                  f"stock you out.",
                          "flag": "crit", "label": "Act now"})

        cacs = [x.get("cac_blended") for x in team.history[-3:]
                if x.get("cac_blended")]
        if len(cacs) == 3 and cacs[-1] > cacs[0] * 1.15:
            items.append({"title": "Acquisition is getting dearer",
                          "note": f"Cost per customer up {(cacs[-1] / cacs[0] - 1):.0%} "
                                  f"over three months.",
                          "flag": "warn", "label": "Decide"})

        runway = h.get("runway_rounds")
        if runway is not None and runway < 4:
            items.append({"title": "Runway is short",
                          "note": f"{runway:,.1f} months at this burn.",
                          "flag": "crit", "label": "Act now"})

        bought = (db.submission(con, game["round"], team_id) or {}).get("12.1") or []
        for code in bought[:2]:
            row = next((st for st in params.studies if st["code"] == code), None)
            if row:
                items.append({"title": row["name"],
                              "note": f"Bought last month · ±{float(row['error_band']):.0%} "
                                      f"margin of error.",
                              "flag": "ok", "label": "Read"})

        if game["round"]:
            items.append({"title": f"Month {game['round']} report",
                          "note": "Where the month was won and lost.",
                          "flag": "ok", "label": "Read"})

    if rnd:
        submitted = db.submission(con, rnd, team_id)
        items.append({
            "title": f"Submit month {rnd}",
            "note": (f"{len(submitted)} decisions entered. You can revise until the "
                     f"month closes." if submitted
                     else "Nothing entered. Submit nothing and last month's decisions stand."),
            "flag": "ok" if submitted else "",
            "label": "Done" if submitted else "Pending"})
    return items


def standings(con, team_id: str) -> dict | None:
    """The field - but only what this team has paid to know.

    Share comes from the Market Share Report. Without it a team sees its own
    position and an invitation to go and buy the study, which is the lesson.
    """
    game = db.game(con)
    world = db.load_world(con)
    if world is None or not game["round"]:
        return None
    bought = any("MR-03" in ((db.submission(con, r, team_id) or {}).get("12.1") or [])
                 for r in range(1, game["round"] + 1))
    if not bought:
        return {"bought": False}

    names = team_labels(con, list(world.teams))
    rows = []
    for tid, team in world.teams.items():
        h = team.history[-1] if team.history else {}
        rows.append({"team_id": tid, "name": names[tid],
                     "share": h.get("market_share", 0.0),
                     "you": tid == team_id})
    rows.sort(key=lambda r: -r["share"])
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return {"bought": True, "rows": rows,
            "error_band": next((float(s["error_band"]) for s in load_params(con).studies
                                if s["code"] == "MR-03"), 0.05)}


def company_position(con, team_id: str) -> dict | None:
    """What this team owns right now, in the terms a founder would use.

    Before the first round is processed there is no world yet, so the answer
    comes from the founding setup instead. Either way the team gets a straight
    answer to "what have I actually got".
    """
    params = load_params(con)
    world = detailed_world(con)
    if world is not None and team_id in world.teams:
        team = world.teams[team_id]
        h = team.history[-1] if team.history else {}
        return {
            "source": "trading",
            "brand": team_labels(con, [team_id])[team_id],
            "cash": team.cash,
            "credit_drawn": team.credit_drawn,
            "inventory_units": sum(team.inventory.values()),
            # At landed cost, the figure the report's stock table adds up to;
            # a month recorded before stock by product is valued at catalogue
            # cost on the same scale as cost of goods.
            "inventory_value": (
                sum(r["value"] for r in h["stock"]) if h.get("stock") else sum(
                    units * float(params.sku(code)["unit_cost"]) * params["cogs_scale"]
                    for code, units in team.inventory.items() if units)),
            "skus": [params.sku(c)["name"] for c in team.active_skus],
            "rating": getattr(team, "rating", None),
            "nps": h.get("nps"),
            "active_customers": h.get("active_customers"),
            "cs_agents": team.cs_agents,
            "capabilities": sorted(team.capabilities),
            "cod_receivable": team.cod_receivable,
            "in_administration": team.in_administration,
        }

    record = db.founding(con, team_id)
    if record is None:
        return None
    f = founding_from_dict(record["config"], params)
    return {
        "source": "founding",
        "brand": naming.label(team_id, f.brand_name),
        "cash": params["starting_cash"],
        "categories": f.categories,
        "tier": f.tier,
        "model": f.model,
        "skus": [params.sku(c)["name"] for c in f.assortment],
        "shelf": [r for r in product_catalogue(params, f, db.category_pools(con, 1)) if r["chosen"]],
        "margin": blended_margin(product_catalogue(params, f, db.category_pools(con, 1))),
        "allocation": {"Inventory": f.capital_inventory,
                       "Marketing": f.capital_marketing,
                       "Technology": f.capital_technology,
                       "Reserve": f.capital_reserve},
        "headcount": dict(f.headcount),
        "submitted_at": record["submitted_at"],
    }


def endowment(con) -> dict:
    """The identical starting hand every team is dealt (docs/05)."""
    params = load_params(con)
    return {
        "capital": params["starting_cash"],
        "catalogue": len(params.skus),
        "rounds": db.game(con)["total_rounds"],
        "credit_facility": params["credit_ceiling"],
        "credit_rate": params["credit_rate_annual"],
        "payroll": params["payroll_base"],
    }


def team_report(con, team_id: str, round_: int, download: str | None = None,
                month_url=None, instructor: bool = False) -> str | None:
    """Render one team's report as HTML, without touching disk.

    The sections the instructor has hidden for that month are left out, or,
    for the instructor's own copy, shown and labelled. `month_url(m)` links
    every month's report from the top of the page."""
    world = detailed_world(con, round_)
    if world is None or team_id not in world.teams:
        return None
    import tempfile
    from pathlib import Path

    params = load_params(con)
    team = world.teams[team_id]
    # The world blob keeps the brand it was built with. Reading the current one
    # here means a rename shows on every report without rewriting a result.
    name_teams(con, world)
    card =(scoring.final_score(team, params, world.teams, db.memo_rejected(con))
            if round_ >= 2 else None)
    hidden = db.hidden_sections(con, round_)
    months = ([(m, month_url(m)) for m in range(1, (db.game(con)["round"] or 0) + 1)]
              if month_url else None)
    with tempfile.TemporaryDirectory() as tmp:
        return report.render(team, round_, Path(tmp), card, download=download,
                             hidden=set() if instructor else hidden,
                             marked=hidden if instructor else set(),
                             months=months,
                             builds=project_timeline(con, round_).get(team_id)
                             ).read_text(encoding="utf-8")


def rankings(con, upto: int | None = None) -> list[dict]:
    """Every team's standing, month by month: the cumulative score as it stood
    at the end of each month (the final score so far) and that month on its
    own (scoring.month_score), each with its rank. The instructor's console
    shows these from month 1; teams see them once published."""
    game = db.game(con)
    upto = game["round"] if upto is None else upto
    if not upto:
        return []
    params = load_params(con)
    rejected = db.memo_rejected(con)
    labels = team_labels(con)
    total = game["total_rounds"] or 12
    out, before = [], {}
    for month in range(1, upto + 1):
        world = db.load_world(con, month)
        if world is None:
            continue
        rows = []
        for tid, team in world.teams.items():
            if len(team.history) < month:
                continue
            cum = scoring.final_score(team, params, world.teams, rejected)
            alone = scoring.month_score(team, params, world.teams, month, rejected)
            rows.append({"team_id": tid,
                         "name": labels.get(tid) or naming.of(team),
                         "score": cum["total"], "month_score": alone["total"],
                         "insolvent": cum["insolvent"]})
        cum = scoring.ranks({r["team_id"]: r["score"] for r in rows})
        alone = scoring.ranks({r["team_id"]: r["month_score"] for r in rows})
        rows.sort(key=lambda r: (-r["score"], r["name"] or ""))
        for r in rows:
            r["rank"], r["month_rank"] = cum[r["team_id"]], alone[r["team_id"]]
            r["move"] = (before[r["team_id"]] - r["rank"]
                         if r["team_id"] in before else None)
        before = {r["team_id"]: r["rank"] for r in rows}
        out.append({"month": month, "rows": rows,
                    "weight": month * (month + 1) / (total * (total + 1))})
    return out


def team_workbook(con, team_id: str, round_: int,
                  world=None, for_team: bool = False) -> tuple[bytes, str] | None:
    """One team's results, months 1..round_, as an Excel workbook and its
    file name. None when that month has not been run."""
    import re
    from .. import workbook

    world = world or detailed_world(con, round_)
    if world is None or team_id not in world.teams:
        return None
    team = world.teams[team_id]
    if len(team.history) < round_ or round_ < 1:
        return None
    name = team_labels(con, [team_id])[team_id]
    hidden =({m: db.hidden_sections(con, m) for m in range(1, round_ + 1)}
              if for_team else None)
    data = workbook.build(team, load_params(con), name, round_, hidden)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or team_id
    return data, f"{slug}_month_{round_}.xlsx"


def instructor_console(con, round_: int, workbook_url=None,
                       workbooks_zip: str | None = None, memo_url=None,
                       console_url=None, allocation_url: str | None = None) -> str | None:
    world = db.load_world(con, round_)
    if world is None:
        return None
    name_teams(con, world)
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        submitted = db.submissions(con, round_)
        open_codes = [s.code for s in open_decisions(con, round_)]
        published = db.rankings_published(con, round_)
        seen = (f"Teams can see rankings up to month {published}." if published
                else f"Teams cannot see rankings yet: publish them from the admin "
                     f"page (by default from month {db.RANKINGS_FROM}).")
        return console.render(world, load_params(con), Path(tmp),
                              submissions=submitted, open_codes=open_codes,
                              workbook_url=workbook_url,
                              workbooks_zip=workbooks_zip,
                              memo_rejected=db.memo_rejected(con), memo_url=memo_url,
                              footer=version.rules_label(db.rules_from(con)),
                              seen_by_teams=seen,
                              total_rounds=db.game(con)["total_rounds"] or 12,
                              by_round=rankings(con, round_),
                              builds=project_timeline(con, round_),
                              allocation=_safe_replay(con, round_),
                              allocation_url=allocation_url,
                              round_urls=([(r, console_url(r)) for r in
                                           range(1, (db.game(con)["round"] or 0) + 1)]
                                          if console_url else None),
                              ).read_text(encoding="utf-8")


def _safe_replay(con, round_: int):
    """The month rebuilt for the console, or None if it cannot be: the console
    must open whatever happens to the rebuild."""
    try:
        return replay_month(con, round_, labels=team_labels(con))
    except Exception:     # noqa: BLE001 - a missing section, never a broken page
        return None


def all_workbooks(con, round_: int) -> bytes | None:
    """Every team's workbook for the month, in one zip for the instructor."""
    import zipfile

    world = detailed_world(con, round_)
    if world is None:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for team_id in sorted(world.teams):
            made = team_workbook(con, team_id, round_, world)
            if made is not None:
                data, filename = made     # named "Team_3_MUSE_month_8.xlsx"
                z.writestr(filename, data)
    return buf.getvalue()


def export_decisions(con, round_: int) -> str:
    """The escape hatch: the same CSV the file-based runner reads.

    If the app fails mid-class, download this and run the round offline. That
    path is kept working on purpose - nobody is on call.
    """
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["team_id", "decision", "value"])
    submitted = db.submissions(con, round_)
    # Campaigns run until changed, so the file carries the standing setup the
    # app would run - otherwise an offline month silently goes back to broad.
    for row in db.accounts(con, "team"):
        _carry_campaigns(con, submitted, row["team_id"], round_)
    for team_id, decisions in sorted(submitted.items()):
        for code, value in sorted(decisions.items()):
            if code == targeting.DECISION or REGISTRY[code].kind == "range":
                value = json.dumps(value)
            elif code in (PURCHASE, RETURN_DECISION) and isinstance(value, dict):
                value = ";".join(f"{sku}:{float(units):g}" for sku, units in value.items())
            elif isinstance(value, list):
                value = ";".join(str(v) for v in value)
            w.writerow([team_id, code, value])
    return buf.getvalue()


# --- The research desk ---------------------------------------------------------
#
# M16 has always written real findings to team.reports and nothing has ever read
# them. A team bought MR-07 for 75,000, the P&L charged it, the engine computed a
# perception gap - and the student saw no number. Everything below is the reading
# half of a mechanism that was only ever half built.
#
# A finding needs three things to be worth the money: what it says, how much to
# trust it, and which decision it bears on. The table carries all three, because
# a number with no decision attached is trivia.

STUDY_READS = {
    "MR-01": dict(kind="seasonal",
                  asks="How big is each category, and when does the market peak?",
                  bears_on=["1.3", "3.1", "3.2", "7.5", "7.1"],
                  read="A category's orders are shared by every store and rival "
                       "selling it, and you compete only in the categories you "
                       "stock. Repeat orders from your own customers come on top. "
                       "The biggest is not automatically the best: your rivals "
                       "can buy this report too. An index above 1.0 is a month the whole category buys "
                       "more. It does not move YOUR share - it moves the pool "
                       "your share is taken from. Spend and stock into a peak "
                       "you can actually serve; a peak you cannot serve is "
                       "someone else's month."),
    "MR-02": dict(kind="pkr", asks="What is the market really charging, net of promo?",
                  bears_on=["1.1", "1.5"],
                  read="This is the average price of a product across the market, "
                       "after discounts. Your own price against it is your real "
                       "position - not the one on your website."),
    "MR-03": dict(kind="pct", asks="What share of the category is yours?",
                  bears_on=["3.1", "3.2", "3.4", "1.5"],
                  read="Share is the only number here you can only win by "
                       "taking it from somebody. Rising share on falling margin "
                       "is a decision, not an accident."),
    "MR-04": dict(kind="pkr", asks="What are rivals spending to get it?",
                  bears_on=["3.1", "3.2", "3.4", "3.9"],
                  read="Estimated from the outside, and understated on purpose - "
                       "outside-in spend estimates always are. Treat it as a "
                       "floor, not a figure."),
    "MR-05": dict(kind="warning", asks="What is about to happen to the category?",
                  bears_on=["7.5", "7.1", "3.1", "12.5"],
                  read="It catches about three planned events in five, one month "
                       "ahead. Silence is not an all-clear."),
    "MR-06": dict(kind="segments", asks="What do the segments actually trade off?",
                  bears_on=["1.5", "1.1", "2.2", "3.4"],
                  read="The weights are what each segment cares about, and they "
                       "are the only place the trade-offs are written down. A "
                       "segment that weights price at 0.42 will not pay for "
                       "quality you added at a cost."),
    "MR-07": dict(kind="gap", asks="What does the market think of you, against what you deliver?",
                  bears_on=["3.9", "3.8", "7.4", "1.5"],
                  read="Positive means people expect more than you deliver. Past "
                       "about 15%, ratings fall and returns rise the next month. "
                       "Negative means you deliver more than people expect."),
    "MR-08": dict(kind="index", asks="Is brand spend building anything?",
                  bears_on=["3.9", "3.8"],
                  read="Brand equity brings much of your unpaid traffic, and it "
                       "fades every month you do not feed it. Slow to move, "
                       "expensive to rebuild."),
    "MR-09": dict(kind="score", asks="What do customers say after the parcel arrives?",
                  bears_on=["10.1", "7.4", "8.3", "7.2"],
                  read="The cheapest early warning in the catalogue. It turns "
                       "before your revenue does, because unhappy customers stop "
                       "reordering before they stop ordering."),
    "MR-10": dict(kind="pct", asks="How fast is the customer base leaking?",
                  bears_on=["6.1", "2.2", "3.4"],
                  read="A blended monthly churn rate. It climbs when you buy "
                       "customers with discounts: a deal-driven cohort churns at "
                       "more than twice the rate of an organic one, so the mix "
                       "you acquired shows up here months later."),
    "MR-11": dict(kind="pkr", asks="What does a customer cost the rest of the market?",
                  bears_on=["3.1", "3.2", "3.4"],
                  read="Market-level, not yours. Paying well above it means your "
                       "creative or your targeting is doing the work badly; well "
                       "below it usually means you are buying a cheaper customer "
                       "than you think."),
    "MR-12": dict(kind="roas", asks="What did marketing actually contribute?",
                  bears_on=["3.1", "3.2", "3.4", "3.6"],
                  read="The platforms report the number on the left for free and "
                       "over-state it by about a third. The number on the "
                       "right is your net revenue for each rupee of marketing."),
    "MR-13": dict(kind="pct", asks="How big are you beside the other teams?",
                  bears_on=["4.1", "1.1", "1.5"],
                  read="Your share of all the teams' net revenue. You get a "
                       "reading only while you are listed on the marketplace."),
    "MR-14": dict(kind="index", asks="Is your creative good enough to back with more ads?",
                  bears_on=["3.8", "3.1", "11.5"],
                  read="Creative quality as it stood after that month's spending. "
                       "It changes what every ad rupee returns, so check it before "
                       "you raise next month's ad budgets."),
    "MR-15": dict(kind="pct", asks="How many parcels did your couriers deliver?",
                  bears_on=["8.3"],
                  read="The share of parcels your couriers delivered that month. "
                       "Every one they fail is a lost sale that comes back to you."),
    "MR-16": dict(kind="pct", asks="How many orders are coming back?",
                  bears_on=["7.4", "1.5", "10.4", "3.8"],
                  read="The share of last month's deliveries sent back. Weak quality "
                       "raises it, and so does marketing that promises more than "
                       "the product."),
    "MR-17": dict(kind="leadtime", asks="Is the supply chain about to slip?",
                  bears_on=["7.1", "7.5", "7.2", "1.1"],
                  read="It catches about seven shocks in ten. A multiplier above "
                       "1.0 is a month your orders may not land. Note what the "
                       "defence costs before you mount it - cover is cheaper "
                       "than switching supplier, and both are often dearer than "
                       "the shock."),
    "MR-18": dict(kind="index", asks="Does the range fit what people want?",
                  bears_on=["1.1", "1.5", "11.1"],
                  read="Assortment fit against the segments you are actually "
                       "drawing. A low score with high traffic means you are "
                       "bringing the wrong people to the right shop, or the "
                       "reverse."),
    "MR-19": dict(kind="dossier", asks="Everything the competition will tell you from outside.",
                  bears_on=["3.1", "1.1", "1.5", "7.5"],
                  read="Price, your share, rival ad spend and how much stock the "
                       "field is sitting on. Thin cover across the field is a month "
                       "somebody runs out; deep cover is a month somebody "
                       "discounts."),
    "MR-20": dict(kind="index", asks="Could you actually run quick commerce?",
                  bears_on=["8.2", "7.5", "8.3"],
                  read="Readiness is delivery speed and stock depth together. "
                       "Entering without both is a promise you will break in "
                       "public."),
}


# The same studies in a game on engine_repairs, where they measure more: their
# question, and how to read the answer. A reading bought on the older rules
# keeps the words above (_finding tells them apart by what the reading holds).
NEW_STUDY_READS = {
    "MR-06": ("How high a price does each segment accept?",
              "Prices are against what the market charges. The first is the most a "
              "segment pays a brand it does not know, the second the most it pays one "
              "that has earned its standing. Above it, more leave the further you go. "
              "The other columns are how strongly each thing moves that segment: "
              "compare down a column, not across."),
    "MR-12": ("How much extra did your ads sell?",
              "Extra net revenue in that month for each rupee of Meta, Google and "
              "TikTok ads: the month as it was, against the same month with no ads. "
              "Later repeat orders and brand effects are not counted."),
    "MR-13": ("How many of the marketplace's shoppers do you win?",
              "Price and rating decide your rank, and your rank decides your share of "
              "the marketplace's visitors. You get a reading only while you are listed."),
    "MR-15": ("Did your couriers deliver what they state?",
              "Couriers state the share of parcels they deliver. Some months they "
              "deliver less, and every failed parcel is a lost sale that comes back to you."),
    "MR-16": ("Why are parcels coming back?",
              "Each reason needs its own fix. Quality returns need a better product. "
              "Returns because marketing promised more need a better product or less "
              "promise. Your returns policy moves all three."),
}


def _finding(code: str, payload: dict, params, history: dict | None,
             budget: float = 0.0) -> dict | None:
    """One study, rendered as something a student can act on in ten seconds.
    `budget` is the game's shopper budget (`shopper_budget`)."""
    meta = STUDY_READS.get(code)
    study = next((s for s in params.studies if s["code"] == code), None)
    if meta is None or study is None or payload is None:
        return None

    out = {
        "code": code, "name": study["name"],
        "asks": meta["asks"], "read": meta["read"], "kind": meta["kind"],
        "tier": study["tier"],
        "as_of": payload.get("as_of_round"),
        "lagged": payload.get("status") == "lagged",
        "no_data": payload.get("status") == "no_data",
        "band": payload.get("error_band"),
        "bears_on": [{"code": c, "name": REGISTRY[c].name}
                     for c in meta["bears_on"] if c in REGISTRY],
    }
    if code in NEW_STUDY_READS and any(
            payload.get(k) for k in ("basis", "listed", "stated", "parts")):
        out["asks"], out["read"] = NEW_STUDY_READS[code]
    if out["no_data"]:
        out["headline"] = "No data"
        out["detail"] = ("Nothing to measure yet - this study needs the "
                         "decision it reports on to be switched on.")
        return out

    kind, value = meta["kind"], payload.get("reported")
    if kind == "seasonal":
        idx = payload.get("seasonal_index", {})
        months = [(int(r), v) for r, v in sorted(idx.items(), key=lambda kv: int(kv[0]))]
        peak = max(months, key=lambda m: m[1]) if months else None
        out["headline"] = (f"Month {peak[0]} peaks at {peak[1]:.2f}x"
                           if peak else "No forecast")
        out["series"] = [{"label": f"Month {m}", "value": f"{v:.2f}x",
                          "hot": v >= 1.15, "cold": v <= 0.95} for m, v in months]
        if payload.get("categories"):
            top = payload["categories"][0]
            out["size_month"] = max(out["as_of"] or 1, 1)      # bought at set-up: month 1
            out["verdict"] = (
                f"Shoppers choosing a store spend about PKR {payload['market'] / 1e6:,.0f}M "
                f"in month {out['size_month']}. {top['category'].title()} is the largest "
                f"category, at {top['share']:.0%}.")
            out["full_range_items"] = budget > 0
            out["categories"] = [
                {"name": c["category"].title(), "orders": f"{round(c['orders'], -1):,.0f}",
                 "basket": f"{c['items']:.1f}", "size": f"{c['size'] / 1e6:,.1f}M",
                 "share": f"{c['share']:.0%}"} for c in payload["categories"]]
    elif kind == "leadtime":
        view = payload.get("lead_time_forecast", {})
        months = [(int(r), v.get("lead_time_mult", 1.0))
                  for r, v in sorted(view.items(), key=lambda kv: int(kv[0]))]
        worst = max(months, key=lambda m: m[1]) if months else None
        out["headline"] = ("No slip forecast" if not worst or worst[1] <= 1.05
                           else f"Month {worst[0]}: lead times {worst[1]:.1f}x")
        out["series"] = [{"label": f"Month {m}",
                          "value": "normal" if v <= 1.05 else f"{v:.1f}x slower",
                          "hot": v > 1.05, "cold": False} for m, v in months]
    elif kind == "warning":
        warn = payload.get("warning")
        out["headline"] = (f"{EVENT_NAMES.get(warn['event'], warn['event'])} expected in "
                           f"month {warn['round']}"
                           if warn else "Nothing flagged")
        out["quiet"] = warn is None
    elif kind == "segments" and payload.get("basis") == "positioning":
        segs = payload["segments"]
        out["headline"] = f"{len(segs)} segments, with the prices they accept"
        out["segment_prices"] = [
            {"name": s["name"], "share": f"{s['share']:.0%}",
             "repeat": f"{s['repeat_propensity']:.2f}x",
             "new": f"{s['accepts_new'] - 1:+.0%}", "earned": f"{s['accepts_earned'] - 1:+.0%}",
             **{k: f"{s[k]:.2f}" for k in ("worth_pull", "price_pull", "availability", "range")}}
            for s in segs]
    elif kind == "segments":
        segs = payload.get("segments", [])
        out["headline"] = f"{len(segs)} segments, with their trade-offs"
        out["segments"] = [
            {"name": s["name"], "share": f"{s['share']:.0%}",
             "repeat": f"{s['repeat_propensity']:.2f}x",
             "weights": sorted(((k.replace("_", " "), v)
                                for k, v in s["weights"].items()),
                               key=lambda kv: -kv[1])[:3]}
            for s in segs]
    elif kind == "dossier":
        parts = payload.get("bundles", {})
        out["parts"] = [f for f in
                        (_finding(c, p, params, history, budget) for c, p in parts.items())
                        if f]
        cover = payload.get("competitor_stock")
        out["headline"] = (f"The field holds {cover:.1f} weeks of stock"
                           if cover is not None else "Four readings on the field")
        if cover is not None:
            out["verdict"] = ("Thin - somebody is about to run out"
                              if cover < 2.5 else
                              "Deep - somebody is about to discount"
                              if cover > 6.0 else
                              "Normal cover across the field")
    elif kind == "roas" and payload.get("basis") == "incremental":
        free = (history or {}).get("roas_reported")
        out["headline"] = (f"PKR {value:.2f} extra per rupee of ads" if value > 0
                           else "The ads added no sales that month")
        out["compare"] = ({"label": "What the platforms report", "value": f"{free:.2f}x",
                           "label2": "Extra sales your ads brought", "value2": f"{value:.2f}x",
                           "delta": (f"the platforms claim {free / value:.1f} times as much"
                                     if free > value > 0 else "")} if free else None)
    elif kind == "roas":
        free = (history or {}).get("roas_reported")
        out["headline"] = f"{value:.2f}x actually returned"
        out["compare"] = ({"label": "What the platforms report",
                           "value": f"{free:.2f}x",
                           "label2": "What it truly returned",
                           "value2": f"{value:.2f}x",
                           "delta": f"over-attributed by {free / value - 1:.0%}"}
                          if free and value else None)
    elif kind == "gap":
        out["headline"] = f"{value:+.1%}"
        out["verdict"] = ("Over-promising" if value > 0.03
                          else "Under-selling" if value < -0.03
                          else "Promise and delivery are in line")
    elif kind == "pkr":
        out["headline"] = f"PKR {value:,.0f}"
        if payload.get("similar"):
            out["verdict"] = (f"Stores like yours charge about {payload['similar']:.0%} of "
                              "catalogue prices, after discounts.")
    elif kind == "pct":
        out["headline"] = f"{value:.1%}"
    elif kind == "score":
        out["headline"] = f"{value:.0f}"
    elif kind == "index":
        out["headline"] = f"{value:.2f}"
        out["scale"] = "on a 0 to 1 scale"
    else:
        out["headline"] = f"{value:.2f}"

    if payload.get("listed"):
        out["verdict"] = (f"Your share of the marketplace's visitors. Your listing ranks "
                          f"{payload['rank']} of {payload['listed']} listed teams.")
    if payload.get("stated"):
        out["verdict"] = (f"Parcels delivered that month. Your courier mix states "
                          f"{payload['stated']:.1%}.")
    if payload.get("parts"):
        out["verdict"] = "Share of delivered orders sent back, by reason."
        out["series"] = [{"label": label, "value": f"{payload['parts'][k]:.1%}"} for k, label in (
            ("expectation", "Marketing promised more"), ("quality", "Product quality"),
            ("ordinary", "Ordinary returns"))]

    if out.get("band"):
        out["confidence"] = f"plus or minus {out['band']:.0%}"
    return out


def setup_findings(con, team_id: str) -> list[dict]:
    """The studies bought at set-up, ready to read on the set-up page."""
    params = load_params(con)
    config = (db.founding(con, team_id) or {}).get("config", {}) or {}
    held = founding_reports(con, params, team_id, config.get("research"))
    budget = shopper_budget(con, params)
    return [f for f in (_finding(c, p, params, None, budget) for c, p in held.items()) if f]


def research_desk(con, team_id: str) -> dict:
    """Every finding this team has paid for, and what is still on the shelf."""
    params = load_params(con)
    game = db.game(con)
    world = db.load_world(con)
    team = (world.teams.get(team_id) if world else None)
    history = team.history[-1] if team and team.history else None

    findings, seen = [], set()
    budget = shopper_budget(con, params)
    reports = dict(getattr(team, "reports", {}) or {}) if team else {}
    if team is None and game["start_mode"] == "founding":
        # Bought at set-up and readable before the first month runs.
        config = (db.founding(con, team_id) or {}).get("config", {}) or {}
        held = founding_reports(con, params, team_id, config.get("research"))
        reports = {0: held} if held else {}
    for rnd in sorted(reports, reverse=True):
        for code, payload in sorted(reports[rnd].items()):
            if code in seen:
                continue                     # the latest reading is the reading
            seen.add(code)
            found = _finding(code, payload, params, history, budget)
            if found:
                found["bought_round"] = rnd
                findings.append(found)

    order = {"market": 0, "customer": 1, "channel": 2, "operations": 3, "premium": 4}
    findings.sort(key=lambda f: (order.get(f["tier"], 9), f["code"]))

    # What this month's order already contains. Distinct from "owned": a team
    # can hold a reading from month 2 and have commissioned nothing since.
    open_round = game["open_round"]
    ordered = set((db.submission(con, open_round, team_id) or {}).get("12.1") or []) \
        if open_round else set()

    shelf = []
    hidden = withdrawn_studies(con)
    for s in params.studies:
        code, min_round = s["code"], int(s["min_round"])
        if code in hidden:
            continue
        # min_round has sat in studies.csv unread since the catalogue was
        # written. A team could commission Q-Commerce Readiness in month 1 and
        # get a reading on a business that cannot yet be ready for anything.
        locked = open_round is not None and min_round > open_round
        shelf.append({
            "code": code, "name": s["name"], "price": float(s["price"]),
            "tier": s["tier"], "lag": int(s["lag_rounds"]),
            "band": float(s["error_band"]), "min_round": min_round,
            "asks": (NEW_STUDY_READS[code][0] if db.engine_repairs(con) and code in NEW_STUDY_READS
                     else STUDY_READS.get(code, {}).get("asks", s["note"])),
            "owned": code in seen,
            "ordered": code in ordered,
            "locked": locked,
            "can_order": open_round is not None and not locked,
        })
    return {"findings": findings, "shelf": shelf,
            "round": game["round"], "open_round": open_round,
            "ordered_cost": sum(r["price"] for r in shelf if r["ordered"]),
            "roas_reported": (history or {}).get("roas_reported"),
            "spent": _research_spend(con, team_id, params, game["round"])}


def _research_spend(con, team_id: str, params, upto: int) -> float:
    """What research has actually cost, not what the shelf lists.

    A study bought in three separate months is paid for three times, and the
    founding round is half price. Listing each study once at list price would
    understate a team that re-buys and overstate one that bought at founding.
    """
    price = {s["code"]: float(s["price"]) for s in params.studies}
    total = 0.0
    record = db.founding(con, team_id)
    # Before set-up research was charged (db.setup_research) it cost nothing.
    at_setup = ((record or {}).get("config", {}) or {}).get("research", [])
    for code in set(at_setup) if db.setup_research(con) else ():
        total += price.get(code, 0.0) * founding_mod.FOUNDING_RESEARCH_DISCOUNT
    for rnd in range(1, (upto or 0) + 1):
        for code in (db.submission(con, rnd, team_id) or {}).get("12.1", []) or []:
            total += price.get(code, 0.0)
    return total


# --- Campaign setup (3.10) ---------------------------------------------------------
#
# The budgets stay on the decision form. This desk decides how each one is
# spent, next to the numbers last month's campaigns produced, which is the only
# place the choice makes sense - the same reasoning that put studies on the
# research desk.

SLOTS = targeting.MAX_PER_CHANNEL


def campaign_summary(value) -> str:
    if value is None:
        return ""
    if not value:
        return "Broad on every channel"
    counts: dict[str, int] = {}
    for c in value:
        counts[c["channel"]] = counts.get(c["channel"], 0) + 1
    return " · ".join(f"{targeting.CHANNEL_NAMES[ch]} {n}"
                      for ch, n in counts.items())


def _budget(con, team_id: str, round_: int, code: str) -> float:
    for rnd in range(round_, 0, -1):
        value = (db.submission(con, rnd, team_id) or {}).get(code)
        if value not in (None, ""):
            return float(value)
    return float(REGISTRY[code].default_when_disabled)


def campaign_form(form, sold: list[str]) -> tuple[list[dict], list[str], list[dict]]:
    """Read the desk's slots into a campaign list, and say what is wrong.

    The third value is the form as typed, shares unscaled, so a refused save
    can be shown back instead of wiping everything the team entered."""
    raw, errors = [], []
    for ch in targeting.CHANNELS:
        used = []
        for i in range(SLOTS):
            key = f"{ch}_{i}"
            if not form.get(f"use_{key}"):
                continue
            share = (form.get(f"share_{key}") or "").replace("%", "").strip()
            try:
                share_v = float(share) if share else 0.0
            except ValueError:
                errors.append(f"{targeting.CHANNEL_NAMES[ch]} campaign {i + 1}: "
                              f"{share!r} is not a percentage")
                continue
            c = {"channel": ch, "name": (form.get(f"name_{key}") or "").strip()
                 or f"{targeting.CHANNEL_NAMES[ch]} {i + 1}",
                 "share": share_v / 100, "skus": form.getlist(f"skus_{key}"),
                 "_slot": i}
            if ch == "google_search":
                c |= {"keywords": form.get(f"keywords_{key}"),
                      "match": form.get(f"match_{key}")}
            else:
                interests = form.getlist(f"interests_{key}")
                if len(interests) > targeting.MAX_INTERESTS:
                    errors.append(f"{c['name']}: pick at most "
                                  f"{targeting.MAX_INTERESTS} interests")
                c |= {"objective": form.get(f"objective_{key}"),
                      "ages": form.getlist(f"ages_{key}"),
                      "gender": form.get(f"gender_{key}"),
                      "geo": form.getlist(f"geo_{key}"),
                      "interests": interests,
                      "language": form.get(f"language_{key}") or "",
                      "format": form.get(f"format_{key}") or ""}
            used.append(c)
        if form.get(f"ab_{ch}"):
            slots = {int(c["_slot"]) for c in used}
            if {0, 1} <= slots:
                for c in used:
                    if c["_slot"] in (0, 1):
                        c["test"] = "AB"[c["_slot"]]
            else:
                errors.append(f"{targeting.CHANNEL_NAMES[ch]}: an A/B test needs "
                              f"campaigns 1 and 2 both running")
        for c in used:
            c.pop("_slot", None)
        total = sum(c["share"] for c in used) * 100
        if used and abs(total - 100) > 0.5:
            errors.append(f"{targeting.CHANNEL_NAMES[ch]}: the campaigns share "
                          f"{total:.0f}% of the budget; they must share 100%")
        raw.extend(used)
    return (targeting.clean(raw, sold), errors,
            targeting.clean(raw, sold, normalise=False))


def campaign_desk(con, team_id: str, draft: list[dict] | None = None) -> dict:
    """Everything the campaign page shows: the setup, the budgets it splits,
    last month's numbers per campaign, and whether it can be changed now."""
    params = load_params(con)
    game = db.game(con)
    open_round = game["open_round"]
    can_edit = bool(open_round) and any(
        s.code == targeting.DECISION for s in open_decisions(con, open_round))
    at = open_round or game["round"]
    current = standing_campaigns(con, team_id, at) if at else None
    if draft is not None:
        current = draft
    this_month = (db.submission(con, open_round, team_id) or {}) if open_round else {}

    shelf = monthly_catalogue(con, team_id, this_month)
    sold = [r["code"] for r in shelf]
    channels = []
    for ch, code in targeting.CHANNELS.items():
        mine = [c for c in (current or []) if c["channel"] == ch]
        slots = []
        for i in range(SLOTS):
            c = mine[i] if i < len(mine) else None
            slots.append({"key": f"{ch}_{i}", "used": c is not None,
                          "c": c or targeting.blank(ch)
                               | {"name": "", "share": 0.0}})
        channels.append({"code": ch, "name": targeting.CHANNEL_NAMES[ch],
                         "decision": code, "decision_name": REGISTRY[code].name,
                         "budget": _budget(con, team_id, at or 1, code),
                         "slots": slots, "social": ch in targeting.SOCIAL,
                         "broad": not mine,
                         "ab": any(c.get("test") for c in mine)})

    world = db.load_world(con)
    team = world.teams.get(team_id) if world else None
    last = team.history[-1] if team and team.history else None
    if last is not None and "campaigns" in db.hidden_sections(con, len(team.history)):
        last = None             # last month's campaign results are hidden
    return {
        "open_round": open_round, "round": game["round"], "can_edit": can_edit,
        "unlock_round": REGISTRY[targeting.DECISION].unlock_round,
        "set_this_month": targeting.DECISION in this_month,
        "ever_set": current is not None,
        "channels": channels, "shelf": shelf,
        "categories": sorted({r["category"] for r in shelf}),
        "last": (last or {}).get("campaigns") or [], "last_round": game["round"],
        "tests": (last or {}).get("ab_tests") or [],
        "choices": {"ages": list(targeting.AGES), "genders": targeting.GENDERS,
                    "tiers": targeting.TIER_NAMES, "interests": targeting.INTERESTS,
                    "objectives": targeting.OBJECTIVES,
                    "languages": targeting.LANGUAGES, "formats": targeting.FORMATS,
                    "keywords": targeting.KEYWORDS, "matches": targeting.MATCHES},
    }


# --- Performance-marketing guide -----------------------------------------------------

def marketing_guide(con, team_id: str | None) -> dict:
    """What the guide shows beside its prose. The platform audiences and the
    test sizes are read from the same tables and maths the engine uses, so the
    page cannot drift from the game. Who buys each product is not here: that
    is the thing the student is meant to work out."""
    params = load_params(con)
    pools = []
    for ch in targeting.CHANNELS:
        pool = params.platform(ch)
        young = float(pool["age_18_24"]) + float(pool["age_25_34"])
        pools.append({"name": targeting.CHANNEL_NAMES[ch],
                      "women": float(pool["female"]), "under35": young,
                      "t1": float(pool["geo_t1"]),
                      "note": str(pool["note"])})
    sizes = [{"edge": e, "even": targeting.orders_needed(e),
              "sliver": targeting.orders_needed(e, 0.1)}
             for e in (0.05, 0.10, 0.20, 0.30)]
    mine = None
    if team_id:
        world = db.load_world(con)
        team = world.teams.get(team_id) if world else None
        if team and team.history and "campaigns" not in db.hidden_sections(
                con, len(team.history)):
            mine = {"round": len(team.history),
                    "rows": team.history[-1].get("campaigns") or []}
    return {"pools": pools, "sizes": sizes, "mine": mine,
            "retarget_share": round(params["retarget_pool"] / params["targeting_pool_min"], 2),
            "cap": params["targeting_traffic_cap"],
            "interests": list(targeting.INTERESTS.values()),
            "tiers": targeting.TIER_NAMES}


# --- Past games ------------------------------------------------------------------

def final_table(con) -> list[dict]:
    """Where every team finished, from the last round the game processed.

    Ranked by the final score once there is enough history to score (two
    rounds), by net revenue before that. Works on the live game or an archive.
    """
    world = db.load_world(con)
    game = db.game(con)
    if world is None or not game["round"]:
        return []
    params = load_params(con)
    names = team_labels(con, list(world.teams))
    rejected = db.memo_rejected(con)
    rows = []
    for tid, team in world.teams.items():
        h = team.history[-1] if team.history else {}
        score = (scoring.final_score(team, params, world.teams, rejected)
                 if len(team.history) >= 2 else None)
        rows.append({
            "team_id": tid, "team": names[tid],
            "score":score["total"] if score else None,
            "insolvent": bool(score and score["insolvent"]),
            "revenue": _fmt(h.get("revenue_net"), "pkr"),
            "share": _fmt(h.get("market_share"), "pct"),
            "cash": _fmt(h.get("cash_balance"), "pkr"),
            "_revenue": h.get("revenue_net") or 0.0,
        })
    rows.sort(key=lambda r: (-(r["score"] if r["score"] is not None else -1e18),
                             -r["_revenue"]))
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


# --- Preview ------------------------------------------------------------------------

def preview_round(con, memo_url=None) -> tuple[int, str] | None:
    """Run the next month on a throwaway copy and return its console.

    Nothing is saved: the live database is copied into memory, the month runs
    there exactly as Run would run it (the engine is deterministic), and the
    copy is discarded. The instructor sees the rankings before the teams do,
    and before committing to them. With `memo_url` each team's memo can be
    judged here: the verdict is saved on the live game for the open month and
    counts when it runs.
    """
    import sqlite3
    copy = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    copy.row_factory = sqlite3.Row
    try:
        con.backup(copy)
        result = process_round(copy, actor="preview")
        return result["round"], instructor_console(copy, result["round"], memo_url=memo_url)
    finally:
        copy.close()


# --- Working capital loan -----------------------------------------------------------

def _month_need(con, team_id: str, round_: int, current: dict,
                standing: dict | None = None):
    """Month `round_`'s money as the engine will see it, from the decisions as
    they stand on the form: (need, resolved decisions, on loan rules), or None."""
    from .. import loans
    params = load_params(con)
    world = db.load_world(con)
    if world is None:
        world = first_world(con, params, db.game(con))
    team = world.teams.get(team_id)
    if team is None:
        return None
    # Resolved exactly as the engine will resolve them: last month's settings
    # under this month's, then the defaults for anything still blank - so the
    # figures count the marketing a team gets without typing it.
    from ..engine import carry
    g = db.game(con)
    held = getattr(team, "standing", None) or standing or {}
    merged = carry(held, current) if round_ >= db.rules_from(con) else dict(current)
    d = Resolver(preset=g["preset"], round_=round_).resolve(
        merged, founding_mod.held_choices(team, world))
    research = sum(float(params.study(c)["price"]) for c in (d.get("12.1") or [])
                   if c not in withdrawn_studies(con)
                   and any(s["code"] == c for s in params.studies))
    n = loans.need(team, round_, params, d, research, world)
    n["rate"] = params["credit_rate_annual"]
    n["ceiling"] = params["credit_ceiling"]
    return n, d, db.loans(con, round_)


def loan_advice(con, team_id: str, round_: int, current: dict,
                standing: dict | None = None) -> dict | None:
    """What month `round_` needs and what the team owes, for the loan tile.

    Worked from the decisions as they stand on the form - saved this month,
    else carried from last - so the suggestion moves when the team changes its
    stock order or marketing and saves. None in a game on the automatic line.
    """
    from .. import loans
    if not db.loans(con, round_):
        return None
    got = _month_need(con, team_id, round_, current, standing)
    if got is None:
        return None
    n = got[0]
    n["suggest"] = min(n["need"], n["headroom"])
    n["approved"] = current.get(loans.APPROVE)
    return n


def cash_balance(con, team_id: str, round_: int, current: dict,
                 standing: dict | None = None) -> dict | None:
    """The month's cash balance for the form: cash available (with the loan
    applied for, or what is left on the automatic line), what the decisions
    spend, and what is left. `fits` is False when spending runs past the cash."""
    from .. import loans
    got = _month_need(con, team_id, round_, current, standing)
    if got is None:
        return None
    n, d, on_loans = got
    return {**n, **loans.check(n, loans.approved_of(n, d, on_loans)), "loans": on_loans}


def auto_order_note(bal: dict) -> str | None:
    """What a blank stock order will buy when the cash and loan cannot pay for
    all of it - said after a save, so the month is never cut by surprise."""
    if not bal or not bal.get("stock_auto") or bal.get("auto_short", 0) < 1:
        return None
    pkr = lambda v: f"PKR {v:,.0f}"
    more = min(bal["auto_short"], max(0.0, bal["headroom"] - bal["approved"]))
    head = (f"Stock to purchase is blank, so we order for you: your cover target needs about "
            f"{bal['stock_units'] or 0:,.0f} units ({pkr(bal['stock'])}). ")
    if bal.get("auto_none"):
        body = (f"With the cash and loan available we could buy only about {bal['auto_units']:,.0f} "
                f"units, below {bal['supplier']}'s minimum order of {bal['moq']:,.0f}, so no "
                f"stock will be ordered this month. ")
    else:
        body = (f"With the cash and loan available we will buy about {bal['auto_units']:,.0f} "
                f"units ({pkr(bal['auto_funded'])}). ")
    way = (f"Approve {pkr(more)} more working capital loan to buy more, or enter your own "
           f"stock order." if more >= 1 and bal.get("loans") else "Enter your own stock order "
           f"to choose what is bought.")
    return head + body + way


def cash_refusal(bal: dict) -> str:
    """Why a month that spends more than its cash cannot be saved, and the way out."""
    pkr = lambda v: f"PKR {v:,.0f}"
    over = bal["planned"] - max(bal["available"], 0.0)
    head = bal["headroom"] - (bal["approved"] if bal["loans"] else bal["headroom"])
    way = (f"Apply for a bigger working capital loan (you can borrow up to {pkr(bal['headroom'])} "
           f"in all) or cut spending by {pkr(over)}." if bal["loans"] and head > 0 else
           f"Cut spending by {pkr(over)}.")

    return (f"Not enough cash: this month's stock, marketing and other spending come to "
            f"{pkr(bal['planned'])}, but only {pkr(max(bal['available'], 0.0))} is available "
            f"after the supplier bills and running costs due this month. {way}")


# --- Handbook: the operations score -------------------------------------------------

def operations_guide(con) -> dict:
    """How decisions drive the operations pillar, with every number read from
    the game's own parameters and scorecard - so the handbook cannot drift from
    what the engine does."""
    from ..modules.m10_fulfilment import DEFAULT_MIX
    params = load_params(con)
    measures = {key: (label, pts, anchors, kind)
                for name, _, _, ms in scoring.SCORECARD if name.startswith("Operational")
                for key, label, pts, anchors, kind in ms}
    couriers = {c["code"]: c for c in params.couriers}

    def mix_success(mix):
        return sum(share * float(couriers[c]["success_rate"]) for c, share in mix.items())

    def refused(incentive):
        cod = max(0.0, params["cod_share_base"] - 2.4 * incentive)
        rto = params["rto_base"] * (1 - params["rto_prepaid_coef"] * min(1.0, incentive / 0.10))
        return {"incentive": incentive, "cod": cod, "rto": rto, "refused": cod * rto}

    return {
        "points": sum(m[1] for m in measures.values()),
        "measures": measures,
        "couriers": params.couriers,
        "mixes": [("The default mix (30% Speed, 40% Value, 30% Wide)", mix_success(DEFAULT_MIX)),
                  ("All Value Logistics", mix_success({"value": 1.0})),
                  ("All Wide Network", mix_success({"wide": 1.0})),
                  ("All Speed Express", mix_success({"speed": 1.0}))],
        "refused": [refused(i) for i in (0.0, 0.05, 0.10)],
        "return_base": params["return_base"],
        "policies": [("Free returns", params["policy_mult_free_returns"]),
                     ("Customer pays", params["policy_mult_customer_pays"]),
                     ("Restocking fee", params["policy_mult_restocking"])],
        "quality_coef": params["return_quality_coef"],
        "write_off": 1 - params["resell_rate"],
        # Only a game on the repairs charges what is lost on refused parcels.
        "refused_loss": 1 - params["rto_recovery"] if db.engine_repairs(con) else 0.0,
        "capacity": 6000, "capacity_3pl": 4000,
        "suppliers": params.suppliers,
        "weeks": {t: 52 / t for t in measures["turns"][2]},
    }


def customer_guide(con) -> dict:
    """How decisions drive the customer value pillar, from the game's own
    parameters and scorecard (see operations_guide)."""
    from .. import marketplace
    from ..modules.m00_resolve import PACKAGING_SCORE
    params = load_params(con)
    measures = {key: (label, pts, anchors, kind)
                for name, _, _, ms in scoring.scorecard(db.profit_scoring(con))
                if name.startswith("Customer")
                for key, label, pts, anchors, kind in ms}
    measures.setdefault("repeat", measures.get("repeat_kind"))    # one lever list for both cards
    how = {"organic": "No paid ads: customers who found you",
           "meta": "Meta ads (3.1) the biggest paid budget",
           "google_search": "Google Search ads (3.2) the biggest",
           "tiktok": "TikTok ads (3.4) the biggest",
           marketplace.CHANNEL: "Won on the marketplace (4.1)",
           "deal_driven": "Discounting more than 25%, whatever the channel"}
    channels = []
    for code, label in how.items():
        try:
            c = params.channel(code)
        except Exception:
            continue
        churn = float(c["churn_base"])
        channels.append({"name": c["name"], "how": label, "churn": churn,
                         "months": 1 / churn if churn else 0})
    return {
        "points": sum(m[1] for m in measures.values()),
        "measures": measures,
        "channels": channels,
        "segments": [(s["name"], float(s["repeat_propensity"])) for s in params.segments],
        "crm_full": 400_000, "crm_churn": params["churn_retention_coef"], "crm_repeat": 0.45,
        "experience_coef": params["churn_experience_coef"],
        "tickets": params["ticket_rate"], "agent_capacity": params["agent_capacity"],
        "agent_cost": params["cs_cost_per_agent"], "ai_cs": params["ai_cs_multiplier"],
        "orders_per_agent": params["agent_capacity"] / params["ticket_rate"],
        "rating": {"base": params["rating_base"], "quality": params["rating_aq_coef"],
                   "delivery": params["rating_adr_coef"], "service": params["rating_sla_coef"],
                   "packaging": params["rating_pack_coef"],
                   "pace": params["rating_convergence"]},
        "packaging": PACKAGING_SCORE,
        "horizon": int(params["ltv_horizon_months"]),
    }


def pillar_guide(con) -> dict:
    """The scorecard pillars the handbook has no section of its own for, as
    the scoring guide publishes them: {id: {name, points, summary, rows}}."""
    ids = {"Profitability": "profitability", "Growth": "growth",
           "Cash & capital": "cash-capital", "Decision quality": "decision-quality"}
    return {ids[name]: {"name": name, "points": pts, "summary": summary, "rows": rows}
            for name, pts, summary, rows in scoring.published(db.rules_from(con), db.profit_scoring(con))
            if name in ids}


def scoring_guide(con) -> list[dict]:
    """The scorecard as teams read it: each pillar's measures, how each is
    marked (scoring.published) and the decisions that move it, from the
    handbook's score-impact record."""
    from . import handbook as hb
    rf = db.rules_from(con)
    out = []
    for (name, pts, summary, rows), (_, _, blurb, measures) in zip(
            scoring.published(rf, db.profit_scoring(con)),
            scoring.scorecard(db.profit_scoring(con))):
        keys = [m[0] for m in measures]
        if name == "Decision quality":
            keys = ["decisions", "memo"]
            # Described, not its arithmetic (the playbook carries that).
            rows = [("Decisions taken", None,
                     "Whether you weighed the decisions open to you each month, acting "
                     "or keeping a setting on purpose"),
                    ("Board memo", None,
                     "A memo each month that says what you decided and why, and matches "
                     "the decisions you submitted")]
            if db.positioning_rules(con):
                keys.append("strategy_fit")
                rows.append(("Strategy fit", 3,
                             "Product quality, packaging, brand spending and overheads "
                             "that match the price you charge. The worst match counts most"))
        out.append({
            "name": name, "points": pts, "summary": summary, "blurb": blurb,
            "rows": [{"key": k, "label": label, "points": p, "where": where,
                      "levers": [(c, REGISTRY[c].name, handbook_anchor(c))
                                 for c in hb.levers_for(k)
                                 if c not in cod.DECISIONS or db.cod_rules(con)]}
                     for k, (label, p, where) in zip(keys, rows)],
        })
    return out
