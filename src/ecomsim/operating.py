"""How a store runs its business, and whether its strategy fits together.

Consumer-goods market rules (docs/03, mechanism 11), in games on the positioning
rules. Overheads are a choice (decision 10.5): lean, standard or full service.
It sets payroll and warehouse cost and the service customers meet, which is one
of the five things a brand's standing is earned from (positioning.py). A choice
takes effect the following month and costs money to change, so it is a
commitment, not a monthly dial.

Nobody is fined for a mismatch by decree. A store that charges for a premium and
serves customers on a shoestring loses the standing that justified its price; a
cheap store that runs full service pays for something its buyers do not value.
Strategy fit scores how well the pieces match.
"""
from __future__ import annotations

DECISION = "10.5"
MODELS = ("lean", "standard", "full")
LEVEL = {"lean": 0.0, "standard": 0.5, "full": 1.0}
NAMES = {"lean": "Lean", "standard": "Standard", "full": "Full service"}
PARTS = {"quality": "product quality", "packaging": "packaging",
         "brand": "brand spending", "service": "overheads"}
TOLERANCE = 0.25              # this close to the price level counts as matching


def chosen(d) -> str:
    v = str((d or {}).get(DECISION) or "standard")
    return v if v in MODELS else "standard"


def running(team, d=None) -> str:
    """The model in force: what the team planned last month, or - before its
    first month - what it chooses now."""
    planned = getattr(team, "ops_planned", None)
    return planned or chosen(d)


def change_cost(team, d, params) -> float:
    """What moving to this month's choice costs. The first choice is free."""
    planned = getattr(team, "ops_planned", None)
    return params["ops_change_cost"] if planned and chosen(d) != planned else 0.0


def start_month(team, params, d, ctx) -> None:
    ctx.setdefault("ops_change_cost", {})[team.team_id] = change_cost(team, d, params)
    team.ops_model = running(team, d)
    team.ops_planned = chosen(d)


def overhead_factor(model: str, params) -> float:
    """Payroll and warehouse, against the standard model."""
    return {"lean": 1 - params["ops_lean_saving"], "full": 1 + params["ops_full_extra"]}.get(model, 1.0)


def service_score(model: str, params) -> float:
    """What customers meet, from 0 to 1."""
    return params[f"ops_service_{model}"]


def price_level(price: float) -> float:
    """Where a price sits from low (0, 15% under the market) through the market
    (0.5) to premium (1, 30% over it)."""
    x = 0.5 + (price - 1) / (0.30 if price <= 1 else 0.60)
    return max(0.0, min(1.0, x))


def strategy_fit(team, params, d, price: float) -> dict:
    """How well what a store offers matches what it charges.

    Each part is placed from low to premium and compared with the price. Half
    the mark is the average match and half the worst one, so one piece out of
    step shows.
    """
    from .modules.m00_resolve import TIER_SCORE, _quality_tier
    level = price_level(price)
    lo, hi = TIER_SCORE["economy"], TIER_SCORE["premium"]
    spent = (list(team.brand_spend_history) or [0.0])[-3:]
    parts = {
        "quality": max(0.0, min(1.0, (_quality_tier(team, params, d) - lo) / (hi - lo))),
        "packaging": {"branded": 0.5, "premium": 1.0}.get(str(d.get("8.5") or "basic"), 0.0),
        "brand": min(1.0, sum(spent) / len(spent) / (2 * params["standing_brand_spend"])),
        "service": LEVEL[running_now(team)],
    }
    gaps = {k: v - level for k, v in parts.items()}
    match = {k: 1 - max(0.0, abs(g) - TOLERANCE) / (1 - TOLERANCE) for k, g in gaps.items()}
    worst = min(match, key=match.get)
    return {"fit": 0.5 * match[worst] + 0.5 * sum(match.values()) / len(match),
            "price_level": level, "parts": parts,
            "worst": worst if match[worst] < 1 else None,
            "worst_gap": gaps[worst] if match[worst] < 1 else 0.0}


def running_now(team) -> str:
    return getattr(team, "ops_model", None) or "standard"


def fit_sentence(fit: dict) -> str:
    """One line for the report: what is out of step, if anything."""
    if not fit.get("worst"):
        return "Everything your customers meet matches the price you charge."
    part = PARTS[fit["worst"]]
    if fit["worst_gap"] < 0:
        return f"Your {part} {'are' if part == 'overheads' else 'is'} below what your price promises."
    return f"Your {part} {'cost' if part == 'overheads' else 'costs'} more than your low price can pay for."
