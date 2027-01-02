"""Overheads as a choice (10.5), and whether a strategy fits together."""
import pytest

from ecomsim import bootstrap, loans, operating, params as P, scoring
from ecomsim.engine import run_round
from ecomsim.web import db, service

PREMIUM = {"1.5": "premium", "8.5": "premium", "3.8": 400_000, "3.9": 550_000, "7.4": 250_000}


def _play(months, price=1.0, rules=1, **over):
    p = P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 4, **over})
    w = bootstrap.new_world(p, run_id="ops")
    t = w.teams["team_01"]
    t.sku_prices = {c: float(p.sku(c)["list_price"]) * price for c in t.active_skus}
    for d in months:
        run_round(w, p, {"team_01": dict(d)})
    return p, w, t


def test_the_first_choice_starts_at_once_and_is_free():
    p, _, t = _play([{"10.5": "lean"}])
    ops = t.history[0]["operating"]
    assert ops["model"] == "lean" and ops["change_cost"] == 0
    assert t.history[0]["pnl"]["payroll"] == pytest.approx(p["payroll_base"] * 0.55)


def test_a_change_starts_next_month_and_costs_once():
    p, _, t = _play([{}, {"10.5": "full"}, {}, {}])
    models = [h["operating"]["model"] for h in t.history]
    assert models == ["standard", "standard", "full", "full"]        # and the choice stands
    assert [h["pnl"]["ops_change"] for h in t.history] == [0, p["ops_change_cost"], 0, 0]


def test_premium_needs_full_service_and_a_cheap_store_does_not():
    def profit(price, model, d):
        _, _, t = _play([d | {"10.5": model}] * 12, price)
        return sum(h["ebitda"] for h in t.history)
    assert profit(1.3, "full", PREMIUM) > profit(1.3, "standard", PREMIUM) > profit(1.3, "lean", PREMIUM)
    cheap = {"1.5": "economy", "8.5": "basic", "3.8": 150_000, "3.9": 100_000, "7.4": 200_000}
    assert profit(0.86, "lean", cheap) > profit(0.86, "full", cheap)


def test_strategy_fit_reads_both_kinds_of_mismatch():
    def fit(price, d):
        return _play([d] * 3, price)[2].history[-1]["strategy_fit"]
    good, over = fit(1.35, PREMIUM | {"10.5": "full"}), fit(1.35, PREMIUM | {"10.5": "lean"})
    under = fit(0.85, {"1.5": "economy", "8.5": "basic", "3.9": 0, "10.5": "full"})
    assert good["fit"] > 0.95 > 0.6 > over["fit"]
    assert over["worst"] == "service" and over["worst_gap"] < 0
    assert under["worst"] == "service" and under["worst_gap"] > 0
    assert "below what your price promises" in operating.fit_sentence(over)


def test_fit_is_three_of_the_ten_decision_points():
    p, w, t = _play([PREMIUM | {"10.5": "full"}] * 3, 1.35, profit_scoring=1)
    parts = scoring.breakdown(t, p, w.teams)
    assert parts["strategy_fit"]["max"] == pytest.approx(3.0)
    assert parts["decisions"]["max"] == pytest.approx(5.0)
    p6 = sum(v["points"] for k, v in parts.items() if scoring.PILLAR_OF[k] == "p6")
    assert p6 == pytest.approx(scoring.final_score(t, p, w.teams)["p6"])


def test_the_loan_quote_carries_the_choice_and_the_cost_of_changing_it():
    p, w, t = _play([{}])
    same, change = (loans.fixed_costs(p, t, {"10.5": m}, w) for m in ("standard", "full"))
    assert change - same == pytest.approx(p["ops_change_cost"])       # full starts next month


def test_games_off_the_rules_have_no_such_choice():
    p, _, t = _play([{"10.5": "lean"}] * 2, rules=0)
    h = t.history[-1]
    assert h["pnl"]["payroll"] == p["payroll_base"] and "strategy_fit" not in h


def test_the_form_offers_it_only_in_games_on_the_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "POSITIONING_FOR_NEW_GAMES", True)
    db.init(tmp_path / "g.db", "t", 4)
    con = db.connect(tmp_path / "g.db")
    assert "10.5" in {s.code for s in service.open_decisions(con, 1)}
    con.execute("UPDATE game SET positioning_rules = 0")
    assert "10.5" not in {s.code for s in service.open_decisions(con, 1)}


def test_the_report_shows_strategy_fit_even_with_the_stock_section_hidden(tmp_path):
    from ecomsim import report
    p, w, t = _play([PREMIUM | {"10.5": "lean"}] * 3, 1.35)
    page = report.render(t, 3, tmp_path, None, hidden={"stock"}).read_text()
    assert "Does Your Strategy Fit Together?" in page
    assert "Stock by Product, End of Month" not in page
