"""Buying terms: large regular orders cost less.

Consumer-goods market rules (docs/03, mechanism 10), in games on the positioning
rules. The more units of each product a store buys, month after month, the less
its supplier charges. Judged on the last three months of orders, so it is built
up like a brand's standing; one large order earns little. Open to every store,
and worth most to one that sells a lot at a low price. What it costs to run the
shop is the other half (operating.py).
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
