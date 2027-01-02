"""The free-delivery bar (2.4) and the delivery fee, in games on the positioning rules."""
import pytest

from ecomsim import bootstrap, delivery, params as P, workbook
from ecomsim.engine import run_round

PARAMS = P.load()


def _play(months, price=1.0, rules=1, **over):
    p = P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 4, **over})
    w = bootstrap.new_world(p, run_id="bar")
    t = w.teams["team_01"]
    t.sku_prices = {c: float(p.sku(c)["list_price"]) * price for c in t.active_skus}
    for d in months:
        run_round(w, p, {"team_01": dict(d)})
    return p, w, t


def test_free_delivery_charges_nobody_and_moves_no_basket():
    t = delivery.terms(0, 3000, PARAMS)
    assert (t["payers"], t["load"], t["lift"]) == (0, 0, 1)


def test_the_bar_is_judged_against_the_stores_own_basket():
    small, large = delivery.terms(3000, 2000, PARAMS), delivery.terms(3000, 4500, PARAMS)
    assert small["payers"] > 2 * large["payers"]
    same = delivery.terms(6000, 4000, PARAMS)
    assert delivery.terms(3000, 2000, PARAMS)["payers"] == pytest.approx(same["payers"])


def test_a_higher_bar_charges_more_orders_and_stops_moving_baskets():
    bars = [delivery.terms(b, 3000, PARAMS) for b in (1500, 2500, 3500, 4500, 9000, 30000)]
    assert [b["payers"] for b in bars] == sorted(b["payers"] for b in bars)
    assert all(0 <= b["payers"] <= 1 for b in bars)
    assert bars[3]["lift"] > bars[1]["lift"] > 1 and bars[-1]["lift"] < 1.005


def test_a_high_bar_costs_orders_at_a_low_and_a_high_price():
    def kept(price):
        run = lambda bar: sum(h["orders"] for h in _play([{"2.4": bar}] * 6, price)[2].history)
        return run(6000) / run(0)
    assert kept(0.85) < 1 and kept(1.25) < 1


def test_the_fee_is_collected_and_the_pnl_and_cash_add_up():
    p, _, t = _play([{"2.4": 4000}] * 3)
    for h in t.history:
        x = h["pnl"]
        assert 0 < x["delivery_fees"] <= h["orders"] * h["delivery_terms"]["payers"] * p["delivery_fee"]
        assert x["fulfilment"] == pytest.approx(
            x["pick_pack"] + x["packaging"] + x["tpl"] + x["courier"] - x["delivery_fees"])
        c = h["cash_flow"]
        assert (c["opening"] + c["receipts"] - c["supplier_payments"] - c["operating"]
                - c["interest"] - c["capex"] + c["credit_draw"]) == pytest.approx(c["closing"])


def test_the_workbook_shows_the_fee_and_still_adds_up():
    import io
    openpyxl = pytest.importorskip("openpyxl")
    p, _, t = _play([{"2.4": 4000}] * 2)
    wb = openpyxl.load_workbook(io.BytesIO(workbook.build(t, p, "Test", 2)), data_only=True)
    rows = {r[0].value: [c.value for c in r[1:]] for r in wb["P&L"].iter_rows() if r[0].value}
    for got, con, h in zip(rows["Delivery fees paid by customers"], rows["Contribution"], t.history):
        assert got == pytest.approx(h["pnl"]["delivery_fees"])
        assert con == pytest.approx(h["pnl"]["contribution"])


def test_strategy_fit_reads_the_shelf_price():
    fit = [_play([{"2.4": bar}])[2].history[0]["strategy_fit"]["price_level"] for bar in (0, 9000)]
    assert fit[0] == pytest.approx(fit[1], abs=0.01)


def test_games_without_the_rule_are_untouched():
    h = _play([{"2.4": 4000}], rules=0)[2].history[0]
    assert h["pnl"]["delivery_fees"] == 0 and "delivery_terms" not in h
