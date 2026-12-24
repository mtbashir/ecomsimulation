"""A low-cost operation: what selling a lot of a few things saves.

Consumer-goods market rules (docs/03, mechanism 10), in games on the positioning
rules. A store that competes on price has to cost less to run, or its low price
only gives margin away. Two savings, open to every store:

- *buying terms*: the more units of each product it buys, month after month, the
  less its supplier charges. Judged on the last three months of orders, so it is
  built up like a brand's standing; one large order earns little.
- *a no-frills shop*: economy quality and basic packaging need fewer people and
  less space, which takes part of the payroll and warehouse bill away - the
  whole of it with a focused range, none with the full catalogue. The same
  choices hold a brand's standing down, so a premium store cannot use it.
"""
from __future__ import annotations

MONTHS = 3


def _between(x: float, lo: float, hi: float) -> float:
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def bulk_volume(team, range_size: int | None = None) -> float:
    """Units bought per product per month over the last three months, times the
    share of those months that had an order. Months before the game count as none."""
    log = list(getattr(team, "buying_log", None) or [])[-MONTHS:]
    n = range_size or len(team.active_skus) or 1
    regular = sum(1 for u in log if u > 0) / MONTHS
    return max(0.0, sum(log)) / MONTHS / n * regular


def record_buying(team, units: float, params) -> None:
    """Add this month's order (less stock sent back) and set the terms the
    supplier gives from next month."""
    team.buying_log = (list(getattr(team, "buying_log", None) or []) + [units])[-MONTHS:]
    team.buying_discount = params["bulk_discount_max"] * _between(
        bulk_volume(team), params["bulk_units_from"], params["bulk_units_full"])


def cost_factor(team) -> float:
    """What the team pays for stock against the supplier's list."""
    return 1.0 - float(getattr(team, "buying_discount", 0.0) or 0.0)


def no_frills(d) -> bool:
    """Economy quality and nothing above basic packaging."""
    return (str(d.get("1.5") or "standard") == "economy"
            and str(d.get("8.5") or "basic") not in ("branded", "premium"))


def overhead_saving(team, params, d) -> float:
    """Share of payroll and warehouse a no-frills shop saves this month."""
    if not no_frills(d) or not team.active_skus:
        return 0.0
    full, none = params["lean_range_full"], params["lean_range_none"]
    return params["lean_overhead_max"] * _between(none - len(team.active_skus), 0.0, none - full)
