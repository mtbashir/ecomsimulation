"""A low-cost operation: large regular orders and a no-frills shop."""
import pytest

from ecomsim import bootstrap, loans, lowcost, params as P
from ecomsim.engine import run_round

PLAIN = {"1.5": "economy", "8.5": "basic"}


def _world(rules=1):
    p = P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 4})
    return p, bootstrap.new_world(p, run_id="low")


def _play(orders, rules=1, **more):
    p, w = _world(rules)
    for u in orders:
        run_round(w, p, {"team_01": {"7.1": u, **more}})
    return p, w.teams["team_01"]


def test_large_regular_orders_earn_a_discount_from_the_next_month():
    p, t = _play([15_000])
    assert t.history[0]["low_cost"]["discount"] == 0.0
    p, t = _play([15_000] * 3)
    assert t.buying_discount > 0.08
    assert t.history[2]["low_cost"]["discount"] < t.buying_discount


def test_one_big_order_earns_far_less_than_the_same_units_spread():
    _, once = _play([30_000, 0, 0])
    _, spread = _play([10_000, 10_000, 10_000])
    assert once.buying_discount == 0.0 < spread.buying_discount


def test_discount_is_capped_and_fades_without_orders():
    p, w = _world()
    t = w.teams["team_01"]
    for _ in range(3):
        lowcost.record_buying(t, 60_000, p)
    assert t.buying_discount == pytest.approx(p["bulk_discount_max"])
    for _ in range(3):
        lowcost.record_buying(t, 0, p)
    assert t.buying_discount == 0.0


def test_the_discount_lowers_what_orders_and_goods_cost():
    from ecomsim.modules.m03_supply import landed_index
    p, w = _world()
    t = w.teams["team_01"]
    code = t.active_skus[0]
    full = landed_index(t, code)
    t.buying_discount = 0.10
    assert landed_index(t, code) == pytest.approx(full * 0.9)


def test_only_a_no_frills_shop_saves_overheads():
    p, w = _world()
    t = w.teams["team_01"]
    t.active_skus = t.active_skus[:12]
    assert lowcost.overhead_saving(t, p, PLAIN) == pytest.approx(p["lean_overhead_max"])
    assert lowcost.overhead_saving(t, p, PLAIN | {"8.5": "premium"}) == 0
    assert lowcost.overhead_saving(t, p, {"1.5": "premium"}) == 0
    t.active_skus = [s["code"] for s in p.skus]
    assert lowcost.overhead_saving(t, p, PLAIN) == 0


def test_loan_quote_and_pnl_agree_on_fixed_costs():
    p, w = _world()
    t = w.teams["team_01"]
    quoted = loans.fixed_costs(p, t, PLAIN, w)
    run_round(w, p, {"team_01": dict(PLAIN)})
    pnl = t.history[0]["pnl"]
    assert quoted == pytest.approx(pnl["payroll"] + pnl["warehouse"] + p["tech_fixed_cost"])
    assert quoted < loans.fixed_costs(p)


def test_games_off_the_rules_are_untouched():
    p, t = _play([15_000] * 3, rules=0, **PLAIN)
    assert t.buying_discount == 0.0 and "low_cost" not in t.history[-1]
    assert t.history[-1]["pnl"]["payroll"] == p["payroll_base"]


def test_a_low_price_lifts_conversion_even_for_an_unknown_brand():
    def lift(price):
        p, w = _world()
        t = w.teams["team_01"]
        t.market_standing = 0.15
        t.sku_prices = {c: float(p.sku(c)["list_price"]) * price for c in t.active_skus}
        ctx = run_round(w, p, {"team_01": {"3.8": 0, "3.9": 0}})
        return ctx["cr_parts"]["team_01"]["price"]
    assert lift(0.85) > 1.15 * lift(1.0)


def test_the_cheapest_supplier_makes_a_visibly_worse_product():
    def quality(code, rules=1):
        p, w = _world(rules)
        run_round(w, p, {"team_01": {"7.2": code}})
        return w.teams["team_01"].quality_actual
    assert quality("B") - quality("A") > 0.10
    assert quality("C") > quality("B")
    assert quality("B", 0) - quality("A", 0) < 0.02      # games off the rules


def test_quality_checks_win_part_of_it_back():
    def quality(spend):
        p, w = _world()
        run_round(w, p, {"team_01": {"7.2": "A", "7.4": spend}})
        return w.teams["team_01"].quality_actual
    assert quality(250_000) > quality(60_000) + 0.03
