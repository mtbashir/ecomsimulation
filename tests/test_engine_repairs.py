"""Engine 2.16.0, stage 1: every unit shipped is accounted for once, and what a team
chose at set-up about payments and service holds until it is changed."""
import io
import json
import re

import pytest
from openpyxl import load_workbook

from ecomsim import bootstrap, coach, founding, params as P, report, scoring, workbook
from ecomsim.engine import run_round
from ecomsim.web import db, service
from ecomsim.web.app import create_app

OPEN = {c: {"enabled": True, "unlock_round": 1} for c in ("1.2", "4.1", "9.2")}
SHOP = {"9.2": 0.06, "1.2": {"SKU-06": {"price": 1500}, "SKU-11": {}}, "4.1": "on"}


def _params(**over):
    return P.load({"category_pools": 1, "positioning_rules": 1, "engine_repairs": 1,
                   "n_teams": 4, **over})


def _play(months=4, decisions=SHOP, p=None, full_costs=True, **over):
    """(params, world, each month's ctx). Packs, the marketplace and a prepaid discount
    are on, so the accounts are tested where orders x a typical basket is wrong."""
    p = p or _params(**over)
    w = bootstrap.new_world(p, run_id="repairs")
    w.full_costs = full_costs
    out = [run_round(w, p, {t: dict(decisions) for t in w.teams}, decision_overrides=OPEN)
           for _ in range(months)]
    return p, w, out


def _web(path, cod=False, gateway="C", cs=7, teams=2):
    """A game whose team_01 chose no cash on delivery, gateway C and 7 agents."""
    _web.passwords = db.init(path, "G", teams, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    f = _founding(service.load_params(con), cod, gateway, cs)
    db.save_founding(con, "team_01", service.founding_to_dict(f), "team_01", submitted=True)
    con.commit()
    return con


def _founding(p, cod=False, gateway="C", cs=7):
    f = founding.Founding.default(p)
    f.cod_enabled, f.gateway = cod, gateway
    f.headcount = {"marketing": 2, "ops": 2, "cs": cs, "analytics": 1}
    return f


def _run(con, **decisions):
    """Run the next month with these decisions for team_01; the world after it."""
    m = db.game(con)["round"] + 1
    if decisions:
        db.submit(con, m, "team_01", decisions, "team_01")
    db.set_game(con, open_round=m)
    service.process_round(con)
    return db.load_world(con)


def _cost(units):
    return sum(v["cost"] for v in units.values())


# --- The switch ---------------------------------------------------------------------

def test_the_switch_is_off_for_the_bare_engine_and_leaves_no_trace():
    p = P.load()
    w = bootstrap.new_world(p, run_id="off")
    assert p["engine_repairs"] == 0 and w.engine_repairs is False
    ctx = run_round(w, p, {})
    team = next(iter(w.teams.values()))
    assert "engine_repairs" not in team.history[-1]
    assert "write_off_refused" not in team.history[-1]["pnl"]
    assert not team.delivered_units and "parcels" not in ctx
    _, w, _ = _play(1)
    assert all(t.history[-1]["engine_repairs"] is True for t in w.teams.values())


def test_new_web_games_have_it_and_games_already_trading_do_not(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "g", 2, admin_password="x")
    con = db.connect(path)
    assert db.engine_repairs(con)
    for rnd, on in ((4, False), (0, True)):
        with con:
            con.execute("UPDATE game SET engine_repairs = NULL, round = ?", (rnd,))
            db.migrate(con)
        assert db.engine_repairs(con) is on
    with con:
        con.execute("UPDATE game SET engine_repairs = 0")
    archived, _ = db.new_game(con, path, "next", 2, 12, "founding", False)
    assert db.engine_repairs(con)
    old = db.connect_archive(archived)
    assert not db.engine_repairs(old)
    old.close()
    with con:
        con.execute("ALTER TABLE game DROP COLUMN engine_repairs")
    assert not db.engine_repairs(con)          # an archive from before it


def test_a_web_month_runs_on_the_games_own_switch(tmp_path):
    for on in (1, 0):
        con = _web(tmp_path / f"{on}.db")
        with con:
            con.execute("UPDATE game SET engine_repairs = ?", (on,))
        w = _run(con)
        assert w.engine_repairs is bool(on)
        assert ("engine_repairs" in w.teams["team_01"].history[-1]) is bool(on)


# --- Units and cost -----------------------------------------------------------------

def test_no_unit_appears_or_disappears():
    """Shelf and parcels on their way back, product by product, every month."""
    p = _params()
    w = bootstrap.new_world(p, run_id="units")
    for m in range(6):
        before = {t: dict(getattr(x, "_pending_rto_units", None) or {}) for t, x in w.teams.items()}
        ctx = run_round(w, p, {t: dict(SHOP) for t in w.teams}, decision_overrides=OPEN)
        for tid, team in w.teams.items():
            moves, sold = ctx["stock_moves"][tid], ctx["sku_sales"][tid]
            parcels, back = ctx["parcels"][tid], ctx["returned_units"][tid]
            pending = team._pending_rto_units
            assert moves["returned"] == before[tid]
            for c in set(moves["open"]) | set(sold) | set(pending) | set(team.inventory):
                n = lambda d: d.get(c, {}).get("units", 0.0)
                new = (p["rto_recovery"] * (n(parcels["refused"]) + n(parcels["failed"]))
                       + p["resell_rate"] * n(back))
                shipped = sold.get(c, {}).get("sold", 0.0)
                assert sum(n(x) for x in parcels.values()) == pytest.approx(shipped)
                assert (moves["open"].get(c, 0) + before[tid].get(c, 0)
                        + moves["received"].get(c, 0) - moves["to_supplier"].get(c, 0)
                        - shipped + new) == pytest.approx(
                    team.inventory.get(c, 0) + pending.get(c, 0))
        if m:
            assert sum(v["units"] for v in back.values()) > 0


def test_returned_units_are_last_months_deliveries_at_last_months_cost():
    p, w, (_, before, now) = _play(3)
    for tid in w.teams:
        sent, back = before["parcels"][tid]["delivered"], now["returned_units"][tid]
        rate = now["return_rate"][tid]
        assert sum(v["units"] for v in back.values()) == pytest.approx(
            rate * sum(v["units"] for v in sent.values()))
        pull = {c: back[c]["units"] / sent[c]["units"] for c in sent if sent[c]["units"] > 0}
        lean = {c: float(p.sku(c)["return_propensity"]) for c in pull}
        dear, cheap = max(pull, key=lean.get), min(pull, key=lean.get)
        assert pull[dear] / pull[cheap] == pytest.approx(lean[dear] / lean[cheap])
        for c in pull:
            assert back[c]["cost"] / back[c]["units"] == pytest.approx(
                sent[c]["cost"] / sent[c]["units"])


def test_no_product_comes_back_more_than_it_was_delivered():
    from types import SimpleNamespace
    from ecomsim.modules.m11_returns import _restock_returns
    p = _params()
    ranked = sorted(p.skus, key=lambda s: float(s["return_propensity"]))
    low, high = ranked[0]["code"], ranked[-1]["code"]
    team = SimpleNamespace(team_id="t", _pending_rto_units={}, pending_fx={}, delivered_units={
        low: {"units": 1000.0, "cost": 1000.0}, high: {"units": 10.0, "cost": 20.0}})
    ctx = {"parcels": {"t": {"delivered": {}}}}
    _restock_returns(team, p, ctx, 1.0)
    back = ctx["returned_units"]["t"]
    assert back[high] == {"units": 10.0, "cost": 20.0} and back[low]["units"] <= 1000.0


def test_every_rupee_of_stock_shipped_is_kept_restocked_or_written_off():
    p, w, months = _play(5)
    for ctx in months:
        for tid in w.teams:
            pnl = ctx["pnl"][tid]
            lost = _cost(ctx["parcels"][tid]["refused"]) + _cost(ctx["parcels"][tid]["failed"])
            back = _cost(ctx["returned_units"][tid])
            restocked = p["rto_recovery"] * lost + p["resell_rate"] * back
            assert pnl["cogs"] + pnl["write_off"] + restocked == pytest.approx(ctx["cogs"][tid])
            assert pnl["write_off_refused"] == pytest.approx((1 - p["rto_recovery"]) * lost)
            assert pnl["write_off"] == pytest.approx(
                pnl["write_off_refused"] + (1 - p["resell_rate"]) * back)
    assert pnl["write_off_refused"] > 0 and back > 0


# --- Money --------------------------------------------------------------------------

def test_the_prepaid_discount_comes_off_once():
    p, w, months = _play(3)
    for ctx in months:
        for tid in w.teams:
            pnl, sales = ctx["pnl"][tid], ctx["sku_sales"][tid]
            shelf = sum(v["value"] for v in sales.values())
            off = shelf * ctx["prepaid_share"][tid] * 0.06
            assert off > 0
            assert pnl["prepaid_discount"] == pytest.approx(off)
            assert pnl["gross_revenue"] == pytest.approx(shelf - off)
            # A refused order was cash on delivery: it is given back at full price.
            full = shelf / ctx["orders"][tid]
            paid = full * (1 - ctx["prepaid_share"][tid] * 0.06)
            assert pnl["rto_value"] == pytest.approx(ctx["rto_orders"][tid] * full)
            assert pnl["returns_value"] == pytest.approx(ctx["returned_orders"][tid] * paid)
            assert pnl["net_revenue"] == pytest.approx(
                pnl["gross_revenue"] - pnl["rto_value"] - pnl["returns_value"]
                - ctx["failed_orders"][tid] * paid)


def test_the_market_is_sized_on_what_customers_pay():
    """Repairing the discount must not change how many orders the market holds."""
    worlds = {}
    for on in (0, 1):
        p = _params(engine_repairs=on)
        w = bootstrap.new_world(p, run_id="size")
        run_round(w, p, {t: dict(SHOP) for t in w.teams}, decision_overrides=OPEN)
        worlds[on] = w.market_avg_aov
    assert worlds[1] == pytest.approx(worlds[0])


def test_a_refused_parcel_pays_exactly_two_trips():
    p, w, months = _play(2)
    for ctx in months:
        for tid in w.teams:
            trip = ctx["courier_cost"][tid] / ctx["orders"][tid]
            pnl = ctx["pnl"][tid]
            undelivered = ctx["rto_orders"][tid] + ctx["failed_orders"][tid]
            assert pnl["rto_cost"] == pytest.approx(2 * trip * undelivered)
            assert pnl["courier"] == pytest.approx(trip * ctx["delivered"][tid])
            assert pnl["courier"] + pnl["rto_cost"] + pnl["return_shipping"] == pytest.approx(
                trip * (ctx["orders"][tid] + undelivered + ctx["returned_orders"][tid]))


def test_written_off_stock_takes_no_cash():
    p, w, months = _play(3)
    for ctx in months:
        for tid in w.teams:
            pnl, cash = ctx["pnl"][tid], ctx["cash_flow"][tid]
            assert pnl["write_off"] > 0
            assert cash["operating"] == pytest.approx(
                pnl["fulfilment"] + pnl["rto_cost"] + pnl["return_shipping"]
                + pnl["payment_costs"] + pnl["marketing"] + pnl["commission"]
                + pnl["below_line"] + pnl["quality_premium"])


def test_lifetime_value_takes_the_write_off_once():
    from ecomsim.modules.m12_ledger import _pre_marketing_margin
    p, w, months = _play(3)
    for tid in w.teams:
        pnl = months[-1]["pnl"][tid]
        assert _pre_marketing_margin(tid, p, months[-1]) == pytest.approx(
            (pnl["contribution"] + pnl["marketing"]) / pnl["net_revenue"])


def test_lifetime_value_and_campaigns_use_what_customers_pay():
    from ecomsim.modules.m12_ledger import _ltv
    p, w, months = _play(3)
    for tid, team in w.teams.items():
        ctx, last = months[-1], team.history[-1]
        paid = ctx["aov"][tid] * (1 - ctx["prepaid_share"][tid] * 0.06)
        assert paid < ctx["aov"][tid] * 0.99
        assert ctx["aov_paid"][tid] == pytest.approx(paid)
        assert last["campaigns"] and all(c["aov"] == pytest.approx(paid) for c in last["campaigns"])
        one = ctx | {"aov": {tid: paid}, "aov_paid": None}     # the same sum, by hand
        assert last["ltv"] == pytest.approx(_ltv(team, p, one))


def test_products_add_up_to_the_profit_statement():
    p, w, months = _play(4)
    for team in w.teams.values():
        for h in team.history:
            pnl = h["pnl"]
            for key, want in (("net_sales", pnl["net_revenue"]), ("gross_margin", pnl["gross_profit"]),
                              ("cm", pnl["contribution"])):
                assert sum(r[key] for r in h["products"]) == pytest.approx(want)


# --- What teams read ----------------------------------------------------------------

def _rows(data, sheet):
    rows = load_workbook(io.BytesIO(data), data_only=True)[sheet].iter_rows(values_only=True)
    return [r for r in rows if any(v is not None for v in r)]


def test_the_workbook_adds_up_to_the_engine_and_says_what_changed():
    for on in (1, 0):
        p, w, _ = _play(3, engine_repairs=on)
        team = w.teams["team_01"]
        data = workbook.build(team, p, "Shop", 3)
        pnl = {r[0]: r[1:4] for r in _rows(data, "P&L") if r[0]}
        for i, h in enumerate(team.history):
            for label, key in (("Gross revenue", "gross_revenue"), ("Net revenue", "net_revenue"),
                               ("Gross profit", "gross_profit"), ("Contribution", "contribution"),
                               ("EBITDA", "ebitda"), ("Net profit", "net_profit")):
                assert pnl[label][i] == pytest.approx(h["pnl"][key], abs=0.02)
        assert ("Stock written off" in pnl) is bool(on)
        assert ("Returned stock that cannot be resold" in pnl) is not bool(on)
        everything = " ".join(str(v) for sheet in ("Read me", "P&L", "Products", "Stock", "Products by month")
                              for r in _rows(data, sheet) for v in r if v)
        assert ("refusals, failures and returns" in everything) is bool(on)
        assert ("ack from failed deliveries" in everything) is not bool(on)
        assert ("Delivered orders x each courier" in everything) is bool(on)
        assert ("takes no cash" in everything or "no cash leaves" in everything) is bool(on)
        stock = _rows(data, "Stock")
        head = next(i for i, r in enumerate(stock) if r[0] == "Product")
        for r in stock[head + 1:]:
            if r[0] == "All products":
                break
            assert r[1] + r[2] + r[3] - r[4] - r[5] == pytest.approx(r[6], abs=0.05)


def test_the_report_names_what_came_back(tmp_path):
    for on in (1, 0):
        p, w, _ = _play(2, engine_repairs=on)
        report.render(w.teams["team_01"], 2, tmp_path / str(on))
        html = " ".join(f.read_text() for f in (tmp_path / str(on)).rglob("*.html")).lower()
        assert ("back from refusals, failures and returns" in html) is bool(on)
        assert ("back from failed deliveries" in html) is not bool(on)


def test_the_coach_says_what_refusals_are_a_share_of():
    p, w, _ = _play(1)
    team = w.teams["team_01"]
    said = coach._diagnose("leak", team, p, {}, {"value": 0.05})
    assert "of cash-on-delivery orders" in said[0] and "of last month's deliveries" in said[0]


# --- Set-up choices -----------------------------------------------------------------

def _ran(w, tid="team_01"):
    d = w.teams[tid].standing
    return d["9.1"], d["9.3"], d["10.1"]


def test_set_up_choices_run_from_month_1_until_changed(tmp_path):
    con = _web(tmp_path / "g.db")
    w = _run(con)                                     # a blank month 1
    assert _ran(w) == ("off", "C", 7)
    h = w.teams["team_01"].history[-1]
    # No parcel is refused at the door; a few paid online still come back (2.17.0).
    assert h["cod"]["refused_cod"] == 0 and h["pnl"]["cod_fee"] == 0
    p = service.load_params(con)
    assert h["pnl"]["service_team"] == 7 * p["cs_cost_per_agent"]
    assert _ran(w, "team_02") == ("on", "A", 4)       # never set up: the default set-up
    with con:                                         # closed: still what was running
        for code in ("9.1", "9.3", "10.1"):
            con.execute("INSERT INTO decision_window (round, code, is_open) VALUES (2, ?, 0)", (code,))
    assert service.window_overrides(con, 2)["9.1"] == {"enabled": False}
    assert _ran(_run(con, **{"9.1": "on"})) == ("off", "C", 7)
    assert _ran(_run(con, **{"9.1": "on", "9.3": "B", "10.1": 5})) == ("on", "B", 5)
    assert _ran(_run(con)) == ("on", "B", 5)
    with con:
        con.execute("INSERT INTO decision_window (round, code, is_open) VALUES (5, '9.1', 0)")
    assert _ran(_run(con)) == ("on", "B", 5)


def test_games_without_the_repairs_keep_the_old_defaults(tmp_path):
    con = _web(tmp_path / "g.db")
    with con:
        con.execute("UPDATE game SET engine_repairs = 0")
    assert service.standing_values(con, "team_01", 1) == {}
    assert _ran(_run(con)) == ("on", "A", 4)


def test_each_month_reads_the_switch_from_the_game(tmp_path):
    con = _web(tmp_path / "g.db")
    _run(con)
    with con:
        con.execute("UPDATE game SET engine_repairs = 0")
    w = _run(con)
    assert ["engine_repairs" in h for h in w.teams["team_01"].history] == [True, False]


@pytest.mark.parametrize("typed", ["-5", "4.5", "abc", "nan", "inf", "51"])
@pytest.mark.parametrize("role", ["marketing", "ops", "cs", "analytics"])
def test_set_up_refuses_a_headcount_that_is_not_people(role, typed):
    from werkzeug.datastructures import MultiDict
    p = P.load()
    f = service.founding_from_form(MultiDict({f"head_{role}": typed}), p)
    assert any("headcount" in e for e in founding.validate(f, p))
    for good in ("0", "7", "50"):
        f = service.founding_from_form(MultiDict({f"head_{role}": good}), p)
        assert f.headcount[role] == int(good) and not founding.validate(f, p)


def test_a_blank_headcount_is_the_default():
    from werkzeug.datastructures import MultiDict
    f = service.founding_from_form(MultiDict({"head_cs": " ", "head_ops": ""}), P.load())
    assert f.headcount == founding.Founding().headcount and f.headcount["cs"] == 4


def test_a_saved_headcount_out_of_range_runs_on_the_default(tmp_path):
    p = P.load()
    for saved, ran in ((-5, 4), (999, 4), ("x", 4), (None, 4), (float("nan"), 4), (0, 0), (50, 50)):
        f = founding.Founding.default(p)
        f.headcount = {"cs": saved}
        assert founding.standing_choices(f)["10.1"] == ran
        draft = service.founding_from_dict({"headcount": {"cs": saved}}, p)
        assert draft.headcount["cs"] == ran and not founding.validate(draft, p)
    con = _web(tmp_path / "g.db", cs=-5)
    w = _run(con)
    assert w.teams["team_01"].founding is not None       # still set up, not dropped
    assert w.teams["team_01"].history[-1]["pnl"]["service_team"] == 4 * p["cs_cost_per_agent"]


def test_the_service_team_is_a_whole_number_up_to_500():
    for good in (0, 7, 500.0):
        assert service.validate("10.1", good) is None
    for bad in (-1, 0.5, 501):
        assert service.validate("10.1", bad)


@pytest.mark.parametrize("on", [0, 1])
def test_no_service_team_means_nobody_answers(on):
    """Games begun before engine 2.16.0 kept last month's team."""
    ctx = _play(2, {**SHOP, "10.1": 0}, _params(engine_repairs=on))[2][-1]
    agents = ctx["cs_cost"]["team_01"] / P.load()["cs_cost_per_agent"]
    assert (agents == 0) is bool(on) and (ctx["sla_hit"]["team_01"] == 0) is bool(on)


def test_plan_targets_must_be_ordinary_numbers():
    from werkzeug.datastructures import MultiDict
    p = P.load()
    for name in ("target_cac", "target_repeat_share"):
        f = service.founding_from_form(MultiDict({name: "nan"}), p)
        assert any("target" in e for e in founding.validate(f, p))
        saved = service.founding_from_dict({name: float("inf")}, p)
        assert getattr(saved, name) == 0 and not founding.validate(saved, p)


def test_a_decision_that_is_not_a_number_is_refused():
    for bad in (float("nan"), float("inf")):
        for code, value in (("3.1", bad), ("10.1", bad), ("7.1", bad), ("7.1", {"SKU-06": bad}),
                            ("7.6", {"SKU-06": bad}), ("12.6", bad), ("7.5", bad), ("2.4", bad),
                            ("1.1", {"SKU-06": {"price": bad}}), ("1.2", {"SKU-06": {"price": bad}}),
                            ("8.3", {"speed": bad, "wide": 1.0})):
            assert "not a number" in service.validate(code, value)
    assert service.validate("10.1", 7.0) is None and service.validate("3.1", 0.0) is None
    p = P.load()
    f = founding.Founding.default(p)
    f.capital_marketing = float("nan")
    assert founding.validate(f, p)


def test_an_instructors_default_comes_before_the_set_up_choice():
    from ecomsim.decisions import Resolver
    held = {"9.1": "off", "9.3": "C"}
    got = Resolver(overrides={"9.3": {"enabled": False, "default_when_disabled": "B"},
                              "9.1": {"enabled": False}}).resolve({"9.1": "on"}, held)
    assert got["9.3"] == "B" and got["9.1"] == "off"
    assert Resolver().resolve({"9.1": "on"}, held)["9.1"] == "on"


def test_the_projection_runs_on_the_set_up_choices_and_month_1s_rules(tmp_path, monkeypatch):
    con = _web(tmp_path / "g.db")
    p, seen = service.load_params(con), {}

    def spy(world, *a, **k):
        ctx = run_round(world, *a, **k)
        team = world.teams["team_01"]
        seen.update(ran=_ran(world), pnl=team.history[-1]["pnl"],
                    rules=(world.full_costs, world.affiliates, world.loans, world.engine_repairs))
        return ctx
    monkeypatch.setattr(service, "run_round", spy)
    service.founding_preview(con, _founding(p))
    assert seen["ran"] == ("off", "C", 7)
    assert seen["rules"] == (True, True, True, True)
    assert seen["pnl"]["service_team"] == 7 * p["cs_cost_per_agent"] and seen["pnl"]["tpl"] > 0
    service.founding_preview(con, _founding(p, True, "A", 4))
    assert seen["ran"] == ("on", "A", 4) and seen["pnl"]["rto_value"] > 0


def test_the_month_1_form_and_cash_check_show_the_set_up_choice(tmp_path):
    path = tmp_path / "g.db"
    con = _web(path)
    assert service.standing_values(con, "team_01", 1) == {"9.1": "off", "9.3": "C", "10.1": 7}
    _, d, _ = service._month_need(con, "team_01", 1, {})
    assert (d["9.1"], d["9.3"], d["10.1"]) == ("off", "C", 7)
    db.set_game(con, open_round=1)
    c = create_app(path).test_client()
    c.post("/login", data={"username": "team_01", "password": _web.passwords["team_01"]})
    c.post("/brief")
    html = re.sub(r"\s+", " ", c.get("/submit").data.decode())
    assert "Keep your set-up choice" in html and "Keep last month's setting" not in html
    assert "keep No - prepaid only" in html


# --- Repeatable ---------------------------------------------------------------------

def test_the_same_seed_gives_the_same_result_twice():
    def once():
        p, w, _ = _play(6)
        return json.dumps([(t.history, scoring.final_score(t, p, w.teams))
                           for t in w.teams.values()], sort_keys=True, default=str)
    assert once() == once()
