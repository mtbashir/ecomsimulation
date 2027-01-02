"""Round 0 - the founding round (docs/05-start-mode.md).

Every team receives identical capital and constraints, then makes fourteen
founding choices that produce different but balanced starting positions.

    Year 0 differentiates STRATEGY, not ENDOWMENT.

Teams should end Round 0 with different shapes of business, not different
sizes. Premium positioning yields lower volume, higher margin, higher repeat,
higher CAC, slower growth; value positioning the inverse. Neither is correct,
and the balance constraints below make sure neither is fatal either.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CATEGORIES = ["skincare", "haircare", "hygiene", "homecare", "baby"]
TIERS = {
    # tier -> (price multiplier, unit-cost multiplier, rating bonus, CAC multiplier)
    "value":      (0.86, 0.90, -0.08, 0.88),
    "mainstream": (1.00, 1.00, 0.00, 1.00),
    "premium":    (1.24, 1.13, 0.12, 1.22),
}
MODELS = {
    # model -> (own-site traffic mult, marketplace share, commission exposure)
    "d2c":              (1.12, 0.00, 0.00),
    "hybrid":           (1.00, 0.35, 0.35),
    "marketplace_first": (0.82, 0.65, 0.65),
}
SOURCING = {
    # strategy -> (cost index, lead-time days, FX exposure)
    "local": (1.06, 9, 0.0),
    # "mixed" is no longer a choice a team makes - a team that sources some
    # lines locally and some abroad IS mixed. It stays as the blended fallback
    # for a product nobody assigned, and for records written before the
    # decision moved to the product.
    "mixed": (1.00, 14, 0.5),
    "import": (0.91, 22, 1.0),
}
SOURCING_BASELINE_DAYS = 14.0
TECH_STACKS = {
    # stack -> (capex, ux ceiling, rounds to launch, ongoing per round)
    "basic":    (400_000, 0.55, 0, 40_000),
    "standard": (1_200_000, 0.75, 0, 90_000),
    "custom":   (2_800_000, 0.92, 2, 180_000),
}
FULFILMENT = {"3pl": (0, 1.00), "own": (2_400_000, 0.82)}
GATEWAYS = ["A", "B", "C"]

FOUNDING_RESEARCH = ["MR-01", "MR-06", "MR-11", "MR-15"]
FOUNDING_RESEARCH_DISCOUNT = 0.50


def reference_price(sku: dict, tier: str) -> float:
    """What the catalogue suggests for this product at this positioning.

    The starting point in the form, and the fallback for a product a team
    never priced. Teams are free to ignore it - that is the decision.
    """
    return round(float(sku["list_price"]) * TIERS.get(tier, TIERS["mainstream"])[0])


def cost_multiplier(sourcing: str, tier: str) -> float:
    """How a product's sourcing and the team's positioning scale landed cost."""
    return (SOURCING.get(sourcing, SOURCING["mixed"])[0]
            * TIERS.get(tier, TIERS["mainstream"])[1])


def sourcing_of(f: "Founding", code: str) -> str:
    """How this team sources this product: its own choice, or the default."""
    return (f.sourcing_by_sku or {}).get(code) or f.sourcing


def lead_time_factor(sourcing: str) -> float:
    """How much slower or faster this product is than a mixed supply chain."""
    return SOURCING.get(sourcing, SOURCING["mixed"])[1] / SOURCING_BASELINE_DAYS


def fx_exposure(sourcing: str) -> float:
    """How much of a currency shock this product takes. Local takes none."""
    return SOURCING.get(sourcing, SOURCING["mixed"])[2]


def unit_cost(sku: dict, sourcing: str, tier: str, params=None,
              supplier_index: float = 1.0) -> float:  # noqa: D401
    """What one unit will actually cost, as the P&L will charge it.

    Must agree with M9: catalogue cost times the global cogs scale, the
    supplier's index, and the team's founding cost multiplier. A page that
    quotes a cost the P&L then contradicts is worse than quoting none.
    """
    scale = float(params["cogs_scale"]) if params is not None else 1.0
    return (float(sku["unit_cost"]) * scale * supplier_index
            * cost_multiplier(sourcing, tier))


# What the board has asked of this team. Stated, not scored by the model - it
# is the thing a debrief holds the team's actual decisions against.
OBJECTIVES = [
    ("profitable_growth", "Profitable growth",
     "Grow, but not at the cost of margin. The board wants a business that "
     "pays for itself by the end of the year."),
    ("market_leadership", "Market leadership",
     "Take share. The board will accept thinner margin and a longer wait for "
     "profit to be the largest player in the category."),
    ("loyal_base", "A base that comes back",
     "Repeat purchase and lifetime value over volume. The board would rather "
     "have 30,000 customers who return than 80,000 who do not."),
    ("cash_discipline", "Cash discipline",
     "Survive and self-fund. The board wants the credit facility untouched and "
     "the business standing on its own cash."),
]
OBJECTIVE_LABELS = {code: label for code, label, _note in OBJECTIVES}


class FoundingError(ValueError):
    """A founding configuration that cannot be submitted."""


DEFAULT_HEADCOUNT = {"marketing": 2, "ops": 2, "cs": 4, "analytics": 1}


@dataclass
class Founding:
    """The fourteen Round 0 decisions."""
    brand_name: str = "Unnamed"                       # D0.1 - the consumer brand
    company_name: str = ""                            # D0.1 - the firm behind it
    objective: str = ""                               # D0.1 - the board's mandate
    positioning_statement: str = ""                   # D0.1
    categories: list[str] = field(default_factory=lambda: ["skincare", "haircare"])  # D0.2
    segment_priority: list[str] = field(default_factory=list)                        # D0.3
    tier: str = "mainstream"                          # D0.4
    model: str = "d2c"                                # D0.5
    assortment: list[str] = field(default_factory=list)                              # D0.6
    prices: dict[str, float] = field(default_factory=dict)                           # D0.6
    sourcing: str = "mixed"                           # D0.7 - the default
    sourcing_by_sku: dict[str, str] = field(default_factory=dict)             # D0.7
    capital_inventory: float = 0.0                    # D0.8
    capital_marketing: float = 0.0
    capital_technology: float = 0.0
    capital_reserve: float = 0.0
    tech_stack: str = "standard"                      # D0.9
    fulfilment: str = "3pl"                           # D0.10
    cod_enabled: bool = True                          # D0.11
    gateway: str = "A"
    headcount: dict[str, int] = field(                # D0.12
        default_factory=lambda: dict(DEFAULT_HEADCOUNT))
    research: list[str] = field(default_factory=list)                                # D0.13
    business_plan: str = ""                           # D0.14
    target_repeat_share: float = 0.0                  # stated in the plan
    target_cac: float = 0.0

    @classmethod
    def default(cls, params) -> "Founding":
        """A viable middle-of-the-road configuration, used as the fallback."""
        capital = params["starting_cash"]
        f = cls()
        f.capital_inventory = capital * 0.42
        f.capital_marketing = capital * 0.24
        f.capital_technology = capital * 0.16
        f.capital_reserve = capital * 0.18
        f.assortment = [s["code"] for s in sorted(
            params.skus, key=lambda s: -float(s["revenue_weight"]))[:14]]
        # Deliberately no prices. A team that never opened the form should be
        # priced by its positioning tier, the way a going-concern game is;
        # prices belong to teams that actually set them.
        f.segment_priority = [s["code"] for s in params.segments[:2]]
        return f


# --- Validation ----------------------------------------------------------------

def categories_of(assortment: list[str], params) -> list[str]:
    """The two categories a range leans on most, by the products' weight.

    The engine reads products, not a declared category, so the category focus
    is read off the shelf rather than asked for separately - otherwise a team
    could declare homecare and stock skincare, and the declaration meant nothing.
    """
    weight: dict[str, float] = {}
    for code in assortment:
        sku = next((s for s in params.skus if s["code"] == code), None)
        if sku is not None:
            weight[sku["category"]] = weight.get(sku["category"], 0.0) + \
                float(sku["revenue_weight"])
    return sorted(weight, key=lambda c: (-weight[c], c))[:2]


ROLES = {"marketing": "marketing", "ops": "operations", "cs": "customer service",
         "analytics": "analytics"}
MAX_HEADCOUNT = 50      # people in one role on day one; the service team typically has 3-12


def headcount(f: Founding, role: str) -> int:
    """People hired for a role: the default if a saved record or a draft holds
    anything but a number from 0 to MAX_HEADCOUNT."""
    try:
        people = float((f.headcount or {}).get(role, DEFAULT_HEADCOUNT[role]))
    except (TypeError, ValueError):
        people = -1.0
    return int(people) if 0 <= people <= MAX_HEADCOUNT else DEFAULT_HEADCOUNT[role]


def _whole(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and float(value).is_integer())


def validate(f: Founding, params) -> list[str]:
    """Structural errors. Returns a list; empty means submittable."""
    capital = params["starting_cash"]
    errors: list[str] = []

    if not 1 <= len(f.categories) <= 2 or any(c not in CATEGORIES for c in f.categories):
        errors.append("D0.2: the range needs products from at least one of "
                      + ", ".join(CATEGORIES))
    if len(f.segment_priority) != 2:
        errors.append(
            f"D0.3: choose exactly two priority segments "
            f"(got {len(f.segment_priority)})")
    if f.tier not in TIERS:
        errors.append(f"D0.4: tier must be one of {', '.join(TIERS)}")
    if f.model not in MODELS:
        errors.append(f"D0.5: model must be one of {', '.join(MODELS)}")
    if not 12 <= len(f.assortment) <= 18:
        errors.append(f"D0.6: opening assortment must be 12-18 SKUs (got {len(f.assortment)})")
    for code, price in (f.prices or {}).items():
        if code not in f.assortment:
            continue
        ref = float(params.sku(code)["list_price"])
        if price <= 0:
            errors.append(f"D0.6: {params.sku(code)['name']} needs a price")
        elif price > ref * 4:
            errors.append(
                f"D0.6: {params.sku(code)['name']} at {price:,.0f} is more than "
                f"four times the market reference of {ref:,.0f}")
    if f.sourcing not in SOURCING:
        errors.append(f"D0.7: sourcing must be one of {', '.join(SOURCING)}")
    for code, how in (f.sourcing_by_sku or {}).items():
        if how not in SOURCING:
            errors.append(
                f"D0.7: {params.sku(code)['name']} cannot be sourced {how!r}")
    if f.tech_stack not in TECH_STACKS:
        errors.append(f"D0.9: stack must be one of {', '.join(TECH_STACKS)}")
    if f.fulfilment not in FULFILMENT:
        errors.append("D0.10: fulfilment must be 3pl or own")
    if f.gateway not in GATEWAYS:
        errors.append("D0.11: gateway must be A, B or C")

    for role, name in ROLES.items():
        people = (f.headcount or {}).get(role, 0)
        if not _whole(people) or not 0 <= people <= MAX_HEADCOUNT:
            errors.append(f"D0.12: {name} headcount must be a whole number from 0 to "
                          f"{MAX_HEADCOUNT} (got {people})")

    for name, target in (("repeat order share", f.target_repeat_share),
                         ("cost per new customer", f.target_cac)):
        if not math.isfinite(target or 0):
            errors.append(f"D0.14: the target for {name} is not a number")

    allocated = (f.capital_inventory + f.capital_marketing
                 + f.capital_technology + f.capital_reserve)
    if not abs(allocated - capital) <= 1:          # also catches a value that is no number
        errors.append(
            f"D0.8: allocations total {allocated:,.0f}, must equal {capital:,.0f}")
    if allocated > 0:
        # Floors and ceilings exist because, given a free hand, roughly a third
        # of teams put ~80% of capital into stock and are insolvent by Round 3.
        # That is a real lesson, better taught by a Round 4 squeeze than by
        # elimination in Round 3.
        inv = f.capital_inventory / capital
        if not 0.25 <= inv <= 0.60:
            errors.append(f"D0.8: inventory is {inv:.0%} of capital, must be 25-60%")
        if f.capital_reserve / capital < 0.10:
            errors.append(
                f"D0.8: reserve is {f.capital_reserve / capital:.0%}, must be at least 10%")
        if f.capital_technology / capital > 0.55:
            errors.append(
                f"D0.8: technology is {f.capital_technology / capital:.0%}, at most 55%")

    capex = TECH_STACKS[f.tech_stack][0] if f.tech_stack in TECH_STACKS else 0
    capex += FULFILMENT[f.fulfilment][0] if f.fulfilment in FULFILMENT else 0
    if capex > f.capital_technology + f.capital_reserve:
        errors.append(
            f"D0.9/D0.10: chosen stack and fulfilment need {capex:,.0f} of capex, "
            f"but technology plus reserve is only "
            f"{f.capital_technology + f.capital_reserve:,.0f}")
    return errors


# --- Applying a founding configuration -----------------------------------------

def research_cost(f: Founding, params) -> float:
    """What the studies bought at set-up cost, at the set-up price."""
    return sum(float(params.study(c)["price"]) for c in set(f.research)
               if c in FOUNDING_RESEARCH) * FOUNDING_RESEARCH_DISCOUNT


def apply(f: Founding, team, params, launch_order: bool = True,
          charge_research: bool = False) -> None:
    """Turn founding choices into a starting position, in place.

    Differences show up as the SHAPE of the business - assortment, price tier,
    channel mix, cost base, opening stock - never as more or less endowment.
    """
    price_mult, cost_mult, rating_bonus, _cac = TIERS[f.tier]
    _traffic, mp_share, _comm = MODELS[f.model]
    _cost_index, lead_days, _fx = SOURCING[f.sourcing]
    capex, ux_ceiling, launch_rounds, _ongoing = TECH_STACKS[f.tech_stack]
    fulfil_capex, _fulfil_mult = FULFILMENT[f.fulfilment]

    team.active_skus = list(f.assortment)
    if getattr(team, "basket_factor", None):      # a game on category pools
        from . import mix
        team.basket_factor = mix.range_basket_factor(f.assortment, params, team.shopper_budget)
    team.sku_prices = {c: float(p) for c, p in (f.prices or {}).items()
                       if c in f.assortment and float(p) > 0}
    team.founding = f
    team.price_multiplier = price_mult
    # Sourcing and positioning were described as cost decisions and only ever
    # touched the opening stock purchase. They follow the team now.
    team.cost_multiplier = _cost_index * cost_mult
    # Sourcing is a per-product decision, so the cost, the currency exposure
    # and the wait are per-product too. The team's blended figures above stay
    # as the fallback for anything it never assigned.
    team.sku_sourcing = {c: sourcing_of(f, c) for c in f.assortment}
    team.sku_cost_index = {
        c: cost_multiplier(team.sku_sourcing[c], f.tier) for c in f.assortment
    }
    weights = {c: float(params.sku(c)["revenue_weight"]) for c in f.assortment}
    total = sum(weights.values()) or 1.0
    team.lead_time_multiplier = sum(
        lead_time_factor(team.sku_sourcing[c]) * w / total
        for c, w in weights.items()
    ) or 1.0
    team.traffic_multiplier = _traffic
    team.rating = max(1.0, min(5.0, team.rating + rating_bonus))
    team.ux_score = min(ux_ceiling, 0.62 if launch_rounds == 0 else 0.42)
    team.ux_ceiling = ux_ceiling
    team.cs_agents = headcount(f, "cs")

    # Capex is paid at founding, in full, and is not refundable.
    team.cash = params["starting_cash"] - capex - fulfil_capex
    if charge_research:
        team.cash -= research_cost(f, params)
    if f.fulfilment == "own":
        team.warehouse_capacity = 6_000.0

    # Opening stock is bought with the inventory allocation, not handed over.
    unit_cost = _basket_cost(f, params) * _blended_cost_index(f, params)
    units = f.capital_inventory / max(unit_cost, 1.0)
    from . import mix
    shares = mix.expected_shares(f.assortment, params, bool(getattr(team, "basket_factor", None)),
                                 team.shopper_budget)
    team.inventory = {c: units * s for c, s in shares.items()}
    team.cash -= f.capital_inventory
    if launch_order:
        place_launch_order(f, team, params)


def place_launch_order(f: Founding, team, params) -> None:
    """Swap the going-concern template's pipeline for the team's own launch order.

    bootstrap.new_team opens every business mid-cycle: a purchase order of the
    catalogue's range landing in month 1, suppliers owed for it and for the
    order before it, and couriers owing COD for earlier sales. None of that
    belongs to a business founded this month - the order was not its range,
    the older debt was not its debt, and the COD was for sales it never made.

    What does belong is a launch order: a month of stock for the team's own
    range, at its own landed cost, ordered at set-up on the supplier's normal
    terms. It lands at the start of month 1, so the first month trades at the
    scale the engine is built for (docs/05), and it is owed once, as the terms
    fall due. Customers and brand awareness stay: founding mode starts at a
    working scale by design.
    """
    from .modules import m15_cash

    team.open_pos, team.payables, team.receivables = [], {}, {}
    team.cod_receivable = 0.0
    alloc, cost = launch_order(f, params, pools=bool(getattr(team, "basket_factor", None)),
                               budget=team.shopper_budget)
    team.open_pos.append({"placed": 0, "arrives": 1, "units": alloc, "cost": cost,
                          "supplier": "B", "launch": True})
    m15_cash._schedule(team.payables, 0, cost, params["supplier_terms_days"]
                       / (30.44 * params["round_months"]))
    units = sum(alloc.values())
    team.launch_order = {"units": units, "cost": cost, "supplier": "B",
                         "terms_days": float(params["supplier_terms_days"])}


def launch_order(f: Founding, params, pools: bool = False,
                 budget: float = 0.0) -> tuple[dict[str, float], float]:
    """The launch order a set-up places: units by product, and what it costs.

    A month of baseline demand, split across the team's own range by how much
    each line sells (with category pools, by the size of its category's
    market and that category's basket, which follows the shopper budget when the
    game has one), at the landed cost its sourcing and tier give it from the
    standard supplier - the same cost the engine charges when the stock sells.
    """
    units = (params["baseline_team_revenue"] / params["aov_base"]
             * params["units_per_order"])
    from . import mix
    if pools:
        units *= mix.range_basket_factor(f.assortment, params, budget)
    alloc = {c: units * s
             for c, s in mix.expected_shares(f.assortment, params, pools, budget).items()}
    supplier = next(s for s in params.suppliers if s["code"] == "B")
    cost = sum(u * float(params.sku(c)["unit_cost"]) * float(supplier["cost_index"])
               * cost_multiplier(sourcing_of(f, c), f.tier) * params["cogs_scale"]
               for c, u in alloc.items())
    return alloc, cost


def _blended_cost_index(f: Founding, params) -> float:
    """The team's landed-cost multiplier across the range it chose."""
    tier_cost = TIERS.get(f.tier, TIERS["mainstream"])[1]
    weights = {c: float(params.sku(c)["revenue_weight"]) for c in f.assortment}
    total = sum(weights.values()) or 1.0
    return tier_cost * sum(
        SOURCING.get(sourcing_of(f, c), SOURCING["mixed"])[0] * w / total
        for c, w in weights.items()
    )


# --- Pro-forma preview ---------------------------------------------------------

def pro_forma(f: Founding, params) -> dict:
    """Projected Round 1 position, by RUNNING THE ENGINE for one round.

    This is what makes the founding round safe rather than a blind lottery:
    teams iterate against it before committing. Running the real engine means
    the preview cannot drift from the thing it previews - an approximation
    maintained alongside eighteen modules would.

    It is still a PROJECTION, not a promise: every rival is assumed to be an
    average operator, so Round 1 will deviate. That gap is the first lesson of
    the run, and it lands far better than being blindsided.
    """
    from . import bootstrap
    from .engine import run_round

    p = params
    world = bootstrap.new_world(p, n_teams=4, run_id="proforma")
    tid = next(iter(world.teams))
    apply(f, world.teams[tid], p)

    decisions = {tid: _founding_decisions(f, p)}
    ctx = run_round(world, p, decisions)
    team = world.teams[tid]
    h = team.history[-1]

    capex = TECH_STACKS[f.tech_stack][0] + FULFILMENT[f.fulfilment][0]
    burn = max(-h["pnl"]["ebitda"], 1.0)
    return {
        "sessions": h["sessions"],
        "orders": h["orders"],
        "conversion_rate": h["conversion_rate"],
        "aov_net": h["aov_net"],
        "revenue_gross": h["orders"] * h["aov_net"],
        "revenue_net": h["revenue_net"],
        "gross_margin_pct": h["gross_margin_pct"],
        "contribution_margin_pct": h["contribution_margin_pct"],
        "contribution": h["pnl"]["contribution"],
        "fixed_costs": h["pnl"]["below_line"],
        "ebitda": h["pnl"]["ebitda"],
        "monthly_marketing": h["pnl"]["marketing"],
        "cac": h["cac_blended"],
        "capex": capex,
        "opening_cash": h["cash_balance"],
        "runway_rounds": min(40.0, max(h["cash_balance"], 0.0) / burn),
        "service_level": h["service_level"],
        "binding_constraint": h["binding_constraint"],
    }


def standing_choices(f: Founding) -> dict:
    """The set-up choices that are monthly decisions too: cash on delivery,
    the payment gateway and the service team. They run until changed."""
    return {"9.1": "on" if f.cod_enabled else "off", "9.3": f.gateway,
            "10.1": headcount(f, "cs")}


def held_choices(team, world) -> dict:
    """What those levers run on this month while blank or closed: last month's
    setting, or in month 1 the set-up's. Empty for a team that set nothing up
    or a game without the engine 2.16.0 repairs."""
    f = getattr(team, "founding", None)
    if f is None or not getattr(world, "engine_repairs", False):
        return {}
    standing = getattr(team, "standing", None) or {}
    return {c: standing.get(c, v) for c, v in standing_choices(f).items()}


def _founding_decisions(f: Founding, params) -> dict:
    """The operating decisions a founding configuration implies for Round 1."""
    capital = params["starting_cash"]
    intensity = (f.capital_marketing / capital) / 0.24
    base = {"3.1": 468_000, "3.2": 234_000, "3.4": 168_000,
            "3.8": 200_000, "3.9": 267_000}
    d = {k: v * intensity for k, v in base.items()}
    d["7.2"] = {"local": "C", "mixed": "B", "import": "A"}[f.sourcing]
    d["1.5"] = {"value": "economy", "mainstream": "standard",
                "premium": "premium"}[f.tier]
    d |= standing_choices(f)
    d["4.1"] = "off" if f.model == "d2c" else "basic"
    d["12.1"] = list(f.research)
    return d


def check_balance(f: Founding, params) -> list[str]:
    """Balance constraints on the projection (docs/05).

    Every valid configuration must be viable. Teams should differ in the SHAPE
    of their business, not in whether it can survive.
    """
    pf = pro_forma(f, params)
    target = params["baseline_team_revenue"]
    problems: list[str] = []

    deviation = (pf["revenue_gross"] - target) / target
    if abs(deviation) > 0.15:
        problems.append(
            f"projected revenue {pf['revenue_gross']:,.0f} is {deviation:+.0%} "
            f"against the {target:,.0f} baseline (limit +/-15%)")
    if pf["contribution_margin_pct"] < 0.04:
        problems.append(
            f"projected contribution margin {pf['contribution_margin_pct']:.1%} "
            "is below the 4% floor")
    if pf["runway_rounds"] < 8:
        problems.append(f"projected runway {pf['runway_rounds']:.1f} rounds is below 8")
    return problems


def _basket_price(f: Founding, params) -> float:
    skus = [params.sku(c) for c in f.assortment] or params.skus
    w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    return sum(float(s["list_price"]) * float(s["revenue_weight"]) for s in skus) / w


def _basket_cost(f: Founding, params) -> float:
    skus = [params.sku(c) for c in f.assortment] or params.skus
    w = sum(float(s["revenue_weight"]) for s in skus) or 1.0
    return sum(float(s["unit_cost"]) * float(s["revenue_weight"])
               for s in skus) / w * params["cogs_scale"]
