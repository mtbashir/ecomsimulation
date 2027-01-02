"""Engine 2.16.0, stage 2: events that do what the library says, broken promises that
cost repeat orders, and studies that measure what they claim."""
import copy
import json
import pickle

import pytest

from ecomsim import bootstrap, engine, params as P, scoring
from ecomsim.engine import run_round
from ecomsim.modules import m02_events, m03_supply, m05_perception, m06_traffic
from ecomsim.web import db, service
from ecomsim.web.app import create_app

T = "team_01"
SCHEDULED, STOCHASTIC = dict(m02_events.SCHEDULED), list(m02_events.STOCHASTIC)
OPEN = {c: {"enabled": True, "unlock_round": 1} for c in ("4.1", "9.3", "12.1")}


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No event happens unless a test puts it there."""
    monkeypatch.setattr(m02_events, "SCHEDULED", {})
    monkeypatch.setattr(m02_events, "STOCHASTIC", [])


def _params(**over):
    return P.load({"category_pools": 1, "positioning_rules": 1, "engine_repairs": 1,
                   "n_teams": 4, **over})


def _world(months=0, plan=None, **over):
    p = _params(**over)
    w = bootstrap.new_world(p, run_id="market")
    for _ in range(months):
        run_round(w, p, copy.deepcopy(plan or {}), decision_overrides=OPEN)
    return p, w


def _month(p, w, plan=None):
    """The next month on a copy of the world: (ctx, that world)."""
    w = pickle.loads(pickle.dumps(w))
    return run_round(w, p, copy.deepcopy(plan or {}), decision_overrides=OPEN), w


def _with(monkeypatch, code, month=None):
    if month is None:
        row = next(r for r in STOCHASTIC if r[0] == code)
        monkeypatch.setattr(m02_events, "STOCHASTIC", [(code, 1.0, 1, *row[3:])])
    else:
        monkeypatch.setattr(m02_events, "SCHEDULED",
                            {month: next(v for v in SCHEDULED.values() if v[0] == code)})


# --- Events -------------------------------------------------------------------------

def _paid_ratio(a, b):
    return {c: a["paid_sessions"][T][c] / b["paid_sessions"][T][c] for c in a["paid_sessions"][T]}


def test_ev01_makes_every_paid_channel_dearer(monkeypatch):
    p, w = _world(2)
    usual, _ = _month(p, w)
    _with(monkeypatch, "EV-01", 3)
    hit, after = _month(p, w)
    for ratio in _paid_ratio(hit, usual).values():
        assert ratio == pytest.approx(1 / 1.18)
    rows = {c["channel"]: c["cpm"] for c in after.teams[T].history[-1]["campaigns"]}
    for ch, cpm in rows.items():
        assert hit["channel_inflation"][T][ch] == pytest.approx(
            1.18 * usual["channel_inflation"][T][ch]) and cpm > 0
    again, _ = _month(p, after)                                   # one month only
    assert again["events"] == {}


def test_ev04_always_makes_ads_dearer_and_more_so_when_the_class_spends_more(monkeypatch):
    p, w = _world(5)
    rise = []
    for spend in (0.25, 1.0, 3.0):
        plan = {t: {c: spend * engine.REGISTRY[c].default_when_disabled for c in engine.ADS}
                for t in w.teams}
        monkeypatch.setattr(m02_events, "SCHEDULED", {})
        usual, _ = _month(p, w, plan)
        _with(monkeypatch, "EV-04", 6)
        hit, _ = _month(p, w, plan)
        ratios = _paid_ratio(hit, usual)
        assert all(r < 1 for r in ratios.values())
        rise.append(1 / ratios["meta"])
    assert rise == pytest.approx([1 + 1.2 * p["cpm_inflation_phi"] * s for s in (0.25, 1, 3)])


def test_ev02_takes_orders_and_leaves_every_stores_own_price_alone(monkeypatch):
    p, w = _world(3)
    usual, a = _month(p, w)
    _with(monkeypatch, "EV-02", 4)
    hit, b = _month(p, w)
    assert hit["price_vs_market"] == usual["price_vs_market"]
    assert hit["price_view"] == usual["price_view"]
    assert {t: x.price_gaps for t, x in a.teams.items()} == {t: x.price_gaps for t, x in b.teams.items()}
    for t in w.teams:
        assert hit["potential"][t] < usual["potential"][t]
        lost = {s: 1 - hit["share_detail"]["won"][t][s] / v
                for s, v in usual["share_detail"]["won"][t].items()}
        assert max(lost, key=lost.get) in ("value_seekers", "deal_hunters")
    assert hit["potential"]["inc_a"] > usual["potential"]["inc_a"]
    for _ in range(3):                                            # months 5 to 7, not 8
        hit, b = _month(p, b)
        assert "incumbent_price_mult" in hit["events"]
    assert "incumbent_price_mult" not in _month(p, b)[0]["events"]


def test_ev20_hits_one_gateway_and_only_the_teams_on_it(monkeypatch):
    plan = {t: {"9.3": g} for t, g in zip(("team_01", "team_02", "team_03", "team_04"), "ABCA")}
    p, w = _world(1, plan)
    usual, _ = _month(p, w, plan)
    _with(monkeypatch, "EV-20")
    hit, _ = _month(p, w, plan)
    (target, mult), = hit["event_targets"]["EV-20"].items()
    assert target in "ABC" and mult == pytest.approx(0.82)
    for t, d in plan.items():
        want = 0.82 if d["9.3"] == target else 1.0
        assert hit["gateway_success"][t] == pytest.approx(want * usual["gateway_success"][t])
        assert hit["cr_parts"][t]["payment"] == pytest.approx(want * usual["cr_parts"][t]["payment"])


def test_ev22_hits_one_channel_for_two_months(monkeypatch):
    p, w = _world(3)
    u1, calm = _month(p, w)
    _with(monkeypatch, "EV-22")
    h1, hit = _month(p, w)
    monkeypatch.setattr(m02_events, "STOCHASTIC", [])
    u2, _ = _month(p, calm)
    h2, after = _month(p, hit)
    (target, _), = h1["event_targets"]["EV-22"].items()
    assert h2["event_targets"]["EV-22"] == h1["event_targets"]["EV-22"]
    for h, u in ((h1, u1), (h2, u2)):
        for ch in h["channel_inflation"][T]:
            assert h["channel_inflation"][T][ch] / u["channel_inflation"][T][ch] == pytest.approx(
                1 / 0.85 if ch == target else 1.0)
    assert _month(p, after)[0]["event_targets"] == {}


def test_the_drawn_target_varies_and_every_one_can_be_drawn(monkeypatch):
    p, _ = _world()
    for code, options in (("EV-20", 3), ("EV-22", 3)):
        _with(monkeypatch, code)
        seen = set()
        for i in range(30):
            w = bootstrap.new_world(p, run_id=f"draw{i}")
            seen |= set(run_round(w, p, {})["event_targets"][code])
        assert len(seen) == options


@pytest.mark.parametrize("over", [{"event_severity": 0}, {"events_enabled": 0}])
def test_events_do_nothing_at_severity_0_or_switched_off(monkeypatch, over):
    def play(scheduled, stochastic):
        monkeypatch.setattr(m02_events, "SCHEDULED", scheduled)
        monkeypatch.setattr(m02_events, "STOCHASTIC", stochastic)
        p, w = _world(12, **over)
        out = [[{k: v for k, v in h.items() if k != "events"} for h in t.history]
               for t in w.teams.values()]
        return json.dumps(out, sort_keys=True, default=str)
    ours = {k: v for k, v in SCHEDULED.items() if v[0] in ("EV-01", "EV-02", "EV-04", "EV-09")}
    luck = [(r[0], 1.0, 1, *r[3:]) for r in STOCHASTIC if r[0] in ("EV-20", "EV-22")]
    assert play(ours, luck) == play({}, [])


def test_ev09_raises_cost_as_the_dearer_stock_reaches_the_shelf(monkeypatch):
    """Every unit keeps the currency cost it was bought at, wherever it goes."""
    _with(monkeypatch, "EV-09", 3)
    p, w = _world(2)
    local = w.teams["team_02"]
    local.sku_sourcing = {c: "local" for c in local.active_skus}
    first = None
    for m in range(3, 9):
        before = {t: (dict(x.fx_index), dict(x.pending_fx), dict(x._pending_rto_units),
                      dict(x.inventory), {c: dict(v) for c, v in x.delivered_units.items()},
                      copy.deepcopy(x.open_pos)) for t, x in w.teams.items()}
        # Read first: buying terms move at the end of the month.
        index_now = {t: {c: m03_supply.landed_index(x, c, {}) for c in x.active_skus}
                     for t, x in w.teams.items()}
        ctx = run_round(w, p, {})
        for tid, team in w.teams.items():
            index, pfx, pending, shelf, sent, pos = before[tid]
            for c in team.active_skus:
                landed = [(po["units"][c], po["fx"][c] if "fx" in po else 1.0) for po in pos
                          if po["arrives"] <= m and c in po["units"]]
                units = [(shelf.get(c, 0.0), index.get(c, 1.0)),
                         (pending.get(c, 0.0), pfx.get(c, 1.0)), *landed]
                total = sum(u for u, _ in units)
                assert team.fx_index.get(c, 1.0) == pytest.approx(
                    sum(u * fx for u, fx in units) / total if total else 1.0)
                sold = ctx["sku_sales"][tid][c]
                plain = (float(p.sku(c)["unit_cost"]) * float(ctx["supplier"][tid]["cost_index"])
                         * index_now[tid][c] * p["cogs_scale"])
                assert sold["cogs"] == pytest.approx(sold["sold"] * plain * team.fx_index.get(c, 1.0))
                now, old = team.fx_index.get(c, 1.0), sent.get(c, {}).get("fx", 1.0)
                lost = (ctx["parcels"][tid]["refused"][c]["units"]
                        + ctx["parcels"][tid]["failed"][c]["units"]) * p["rto_recovery"]
                back = ctx["returned_units"][tid][c]["units"] * p["resell_rate"]
                assert team.pending_fx.get(c, 1.0) == pytest.approx(
                    (lost * now + back * old) / (lost + back))
        new = [po for po in w.teams[T].open_pos if po["placed"] == m]
        assert new and all(x == pytest.approx(1.16) for po in new for x in po["fx"].values())
        assert not local.fx_index, "local stock takes none of it"
        if m == 3:
            first = max(w.teams[T].fx_index.values(), default=1.0)
    assert first == 1.0                         # bought before the shock: the old cost
    assert min(w.teams[T].fx_index.values()) > 1.10


def test_a_first_order_for_an_added_product_carries_the_shock(monkeypatch):
    _with(monkeypatch, "EV-09", 3)
    p, w = _world(2)
    w.range_changes = True
    add = next(s["code"] for s in p.skus if s["code"] not in w.teams[T].active_skus)
    run_round(w, p, {T: {"1.3": {"add": [add]}}})
    po = next(x for x in w.teams[T].open_pos if x.get("listing"))
    assert po["fx"] == {add: pytest.approx(1.16)}


def test_old_rules_ignore_the_repaired_events(monkeypatch):
    for code, month in (("EV-02", 4), ("EV-04", 4), ("EV-09", 4)):
        monkeypatch.setattr(m02_events, "SCHEDULED", {})
        p, w = _world(3, engine_repairs=0)
        usual, _ = _month(p, w)
        _with(monkeypatch, code, month)
        hit, after = _month(p, w)
        assert hit["orders"] == usual["orders"] and "event_targets" not in hit
        assert all("fx" not in po for t in after.teams.values() for po in t.open_pos)


# --- Perception ---------------------------------------------------------------------

LOUD = {T: {"1.5": "economy", "7.4": 0, "7.2": "A", "3.8": 2_500_000, "3.9": 2_500_000}}


def _loud(months, **over):
    p = _params(**over)
    w = bootstrap.new_world(p, run_id="loud")
    w.teams[T].cash = 60_000_000.0
    w.teams[T].quality_perceived, w.teams[T].quality_actual = 0.9, 0.4
    return p, w, [run_round(w, p, copy.deepcopy(LOUD)) for _ in range(months)]


def test_a_broken_promise_loses_repeat_orders_and_wins_no_one():
    """Two months later. They used to come back as new customers."""
    _, a, free = _loud(5, gap_repeat_coef=0)
    _, b, paid = _loud(5)
    thr = P.load()["gap_threshold"]
    assert free[0]["perception_gap"][T] > thr and free[1]["perception_gap"][T] > thr
    for m in (0, 1):
        assert paid[m]["repeat_orders"][T] == free[m]["repeat_orders"][T]
    m = 2
    assert paid[m]["repeat_mult"][T] < 0.95
    assert paid[m]["repeat_orders"][T] < 0.97 * free[m]["repeat_orders"][T]
    assert paid[m]["repeat_demand"][T] == pytest.approx(
        free[m]["repeat_demand"][T] * paid[m]["repeat_mult"][T])
    assert paid[m]["sessions_returning"][T] == pytest.approx(
        free[m]["sessions_returning"][T] * paid[m]["repeat_mult"][T])
    # Exactly the same new shoppers are booked. Overflow from sold-out rivals is
    # left out: a store with fewer orders has more room for it.
    def booked(ctx):
        return ctx["new_orders"][T] - (ctx["orders"][T] - ctx["orders_own"][T])
    for m in (2, 3, 4):
        assert booked(paid[m]) == pytest.approx(paid[m]["potential"][T] - paid[m]["repeat_demand"][T])
    m = 2
    assert booked(paid[m]) == pytest.approx(booked(free[m]))
    assert paid[m]["orders"][T] < free[m]["orders"][T]


def test_repeat_orders_lost_to_a_price_are_not_booked_as_new_customers():
    """M12 books the repeat orders M7 and M8 counted, on the site and the marketplace."""
    plan = {T: {"1.1": {s["code"]: {"price": 1.5 * float(s["list_price"])} for s in P.load().skus},
                "4.1": "on"}}
    p, w = _world(2)
    for _ in range(4):
        ctx = run_round(w, p, copy.deepcopy(plan), decision_overrides=OPEN)
        assert ctx["price_keep"][T] < 0.95
        for t in w.teams:
            want = ctx["repeat_demand"][t] + ctx.get("mp_repeat_orders", {}).get(t, 0.0)
            assert ctx["repeat_orders"][t] == pytest.approx(min(want, ctx["orders"][t]))
    assert ctx["mp_repeat_orders"][T] > 0


def test_a_broken_promise_wears_the_brand_three_months_later():
    _, a, _ = _loud(5, gap_brand_decay_coef=0)
    _, b, _ = _loud(5)
    brand = lambda w: [h["brand_equity"] for h in w.teams[T].history]
    gap = [round(x - y, 9) for x, y in zip(brand(a), brand(b))]
    assert gap[:3] == [0, 0, 0] and gap[3] > 0


def test_each_months_penalties_join_those_already_due():
    _, w, _ = _loud(3)
    due = w.teams[T].pending_gap_penalties[4]
    assert set(due) == {"rating", "return_mult", "repeat_mult", "brand_decay_mult"}


def test_repeat_orders_never_go_below_zero():
    _, w, months = _loud(4, gap_repeat_coef=4.0)
    assert all(ctx["repeat_mult"][T] >= 0 and ctx["repeat_demand"][T] >= 0 for ctx in months)


def test_marketplace_buyers_remember_a_broken_promise_too():
    from ecomsim import marketplace
    plan = {T: {"4.1": "on"}}
    p, w = _world(3, plan)
    usual, _ = _month(p, w, plan)
    w.teams[T].pending_gap_penalties[4] = {"repeat_mult": 0.5}
    hit, _ = _month(p, w, plan)
    assert any(marketplace.is_marketplace(c) for c in w.teams[T].cohorts)
    assert hit["mp_repeat_orders"][T] == pytest.approx(0.5 * usual["mp_repeat_orders"][T], rel=0.02)


def test_being_better_than_people_think_costs_no_visits():
    def visits(on):
        p = _params(engine_repairs=on)
        w = bootstrap.new_world(p, run_id="modest")
        w.teams[T].quality_actual, w.teams[T].quality_perceived = 0.9, 0.2
        return run_round(w, p, {T: {"1.5": "premium", "7.4": 400_000}})
    assert visits(0)["traffic_mult"][T] < 1
    assert "traffic_mult" not in visits(1)


# --- Research -----------------------------------------------------------------------

def _buy(codes, **more):
    return {"12.1": list(codes), **more}


def test_mr12_equals_the_same_month_run_without_ads():
    p, w = _world(3)
    plan = {T: _buy(["MR-12"], **{"6.1": 200_000}), "team_02": {"9.2": 0.05}}
    ctx, after = _month(p, w, plan)
    none = copy.deepcopy(plan)
    none[T] |= dict.fromkeys(engine.ADS, 0)
    without, _ = _month(p, w, none)
    assert ctx["without_ads"] == {T: pytest.approx(without["net_revenue"][T], rel=1e-12)}
    ads = sum(ctx["resolved"][T][c] for c in engine.ADS)
    extra = (ctx["net_revenue"][T] - without["net_revenue"][T]) / ads
    from ecomsim.modules import m16_research as m16
    assert m16._true_value(after, p, ctx, T, "MR-12") == pytest.approx(extra)
    report = after.teams[T].queued_reports[0]["report"]
    assert report["basis"] == "incremental"
    assert report["reported"] == pytest.approx(extra, rel=4 * p.study("MR-12")["error_band"])


def test_buying_mr12_changes_nothing_but_its_cost(monkeypatch):
    p, w = _world(3)
    with_it, a = _month(p, w, {T: _buy(["MR-12"])})
    monkeypatch.setattr(engine, "_without_ads", lambda *args: 1.0)       # bought, no replay
    _, b = _month(p, w, {T: _buy(["MR-12"])})
    _, c = _month(p, w, {})
    text = lambda x: json.dumps(x, sort_keys=True, default=str)
    state = lambda world: {t: {k: v for k, v in x.__dict__.items()
                               if k not in ("history", "queued_reports", "founding")}
                           for t, x in world.teams.items()}
    assert text([t.history for t in a.teams.values()]) == text([t.history for t in b.teams.values()])
    assert text(state(a)) == text(state(b))
    price = float(p.study("MR-12")["price"])
    for t in w.teams:
        x, y = a.teams[t].history[-1], c.teams[t].history[-1]
        if t != T:
            assert text(x) == text(y)
        else:
            assert all(x[k] == y[k] for k in ("orders", "revenue_net", "sessions", "stock", "products"))
            assert y["pnl"]["net_profit"] - x["pnl"]["net_profit"] == pytest.approx(price)
            assert y["cash_balance"] - x["cash_balance"] == pytest.approx(price)


def test_one_teams_replay_says_nothing_about_another():
    p, w = _world(3)
    alone = {t: _month(p, w, {t: _buy(["MR-12"])})[0]["without_ads"] for t in w.teams}
    ctx, after = _month(p, w, {t: _buy(["MR-12"]) for t in w.teams})
    for t in w.teams:
        assert set(alone[t]) == {t}
        assert ctx["without_ads"][t] == pytest.approx(alone[t][t], rel=1e-12)
        report, = [q["report"] for q in after.teams[t].queued_reports]
        assert set(report) == {"as_of_round", "reported", "error_band", "status", "basis"}


def test_mr12_has_nothing_to_measure_without_ads():
    p, w = _world(2)
    ctx, after = _month(p, w, {T: _buy(["MR-12"], **dict.fromkeys(engine.ADS, 0))})
    assert "without_ads" not in ctx
    assert after.teams[T].queued_reports[0]["report"]["status"] == "no_data"


def test_mr12_reads_well_whatever_it_finds():
    p = _params()
    for value, said in ((1.25, "PKR 1.25 extra per rupee"), (0.0, "added no sales"), (-0.4, "added no sales")):
        f = service._finding("MR-12", {"status": "ok", "basis": "incremental", "reported": value,
                                       "error_band": 0.12, "as_of_round": 3}, p, {"roas_reported": 6.0})
        assert said in f["headline"] and "not counted" in f["read"]
    old = service._finding("MR-12", {"status": "ok", "reported": 2.0, "error_band": 0.12}, p,
                           {"roas_reported": 3.0})
    assert old["headline"] == "2.00x actually returned"


def test_mr06_reports_the_prices_demand_reads(tmp_path):
    p, w = _world(1)
    _, after = _month(p, w, {T: _buy(["MR-06"])})
    got = after.teams[T].queued_reports[0]["report"]
    for row, seg in zip(got["segments"], p.segments):
        assert row["accepts_new"] == 1 + float(seg["accept_new"])
        assert row["accepts_earned"] == 1 + float(seg["accept_earned"])
        assert (row["worth_pull"], row["price_pull"]) == (float(seg["worth_pull"]), float(seg["price_pull"]))
        assert (row["availability"], row["range"]) == (float(seg["w_availability"]), float(seg["w_fit"]))
    p0, w0 = _world(1, engine_repairs=0)
    _, old = _month(p0, w0, {T: _buy(["MR-06"])})
    before = old.teams[T].queued_reports[0]["report"]
    db.init(tmp_path / "g.db", "g", 2, admin_password="x")
    app = create_app(tmp_path / "g.db")
    for payload, here, not_here in ((got, "Most it pays a new brand", "Cares most about"),
                                    (before, "Cares most about", "Most it pays a new brand")):
        with app.test_request_context():
            macro = app.jinja_env.get_template("_finding.html").module.finding
            html = str(macro(service._finding("MR-06", payload, p, None), links=False))
        assert here in html and not_here not in html


def test_mr13_is_the_share_of_marketplace_shoppers_and_the_rank():
    p, w = _world(2)
    plan = {T: _buy(["MR-13"], **{"4.1": "on"}), "team_02": {"4.1": "on"}, "team_03": _buy(["MR-13"])}
    w.teams["team_02"].rating = 4.9
    ctx, after = _month(p, w, plan)
    got = after.teams[T].reports[3]["MR-13"]
    share = ctx["mp_sessions"][T] / p["mp_pool_sessions"]
    assert 0 < share < 1 and got["reported"] == pytest.approx(share, rel=0.2)
    assert (got["rank"], got["listed"]) == (2, 2)
    assert after.teams["team_03"].reports[3]["MR-13"]["status"] == "no_data"
    assert "ranks 2 of 2" in service._finding("MR-13", got, p, None)["verdict"]


def test_mr15_sets_delivery_beside_what_the_couriers_state(monkeypatch):
    _with(monkeypatch, "EV-01", 3)
    p, w = _world(2)
    ctx, after = _month(p, w, {T: _buy(["MR-15"], **{"8.3": {"speed": 1.0}})})
    stated = next(float(c["success_rate"]) for c in p.couriers if c["code"] == "speed")
    assert ctx["courier_success"][T] == pytest.approx(0.94 * stated)
    got = after.teams[T].reports[3]["MR-15"]
    assert got["stated"] == pytest.approx(stated)
    assert f"{stated:.1%}" in service._finding("MR-15", got, p, None)["verdict"]


def test_mr16_splits_returns_by_reason():
    p, w = _world(2)
    w.teams[T].pending_gap_penalties[3] = {"return_mult": 1.5}
    ctx, after = _month(p, w, {T: _buy(["MR-16"])})
    parts, rate = ctx["return_parts"][T], ctx["return_rate"][T]
    assert sum(parts.values()) == pytest.approx(rate)
    assert parts["expectation"] == pytest.approx(rate / 3)
    bad = p["return_quality_coef"] * (1 - after.teams[T].quality_actual)
    assert parts["quality"] == pytest.approx(rate / 1.5 * bad / (1 + bad))
    got = after.teams[T].reports[3]["MR-16"]
    assert sum(got["parts"].values()) == pytest.approx(got["reported"])
    assert len(service._finding("MR-16", got, p, None)["series"]) == 3


def test_withdrawn_studies_cannot_be_bought_or_charged(tmp_path):
    gone = ["MR-18", "MR-20"]
    for on in (1, 0):
        p, w = _world(4, engine_repairs=on)
        ctx, after = _month(p, w, {T: _buy(gone + ["MR-09"])})
        price = sum(float(p.study(c)["price"]) for c in (["MR-09"] if on else gone + ["MR-09"]))
        assert ctx["research_cost"][T] == price
        assert ("MR-20" in after.teams[T].reports[5]) is not bool(on)

        path = tmp_path / f"{on}.db"
        pw = db.init(path, "G", 2, rounds=12, admin_password="x")
        con = db.connect(path)
        with con:
            con.execute("UPDATE game SET engine_repairs = ?", (on,))
        for m in range(1, 5):
            db.set_game(con, open_round=m)
            service.process_round(con)
        db.set_game(con, open_round=5)
        shelf = {s["code"] for s in service.research_desk(con, T)["shelf"]}
        offered = {o["value"] for o in service.catalogue_options(
            service.load_params(con), "studies", service.withdrawn_studies(con))}
        assert (set(gone) & shelf == set()) is bool(on) and shelf == offered
        c = create_app(path).test_client()
        c.post("/login", data={"username": T, "password": pw[T]})
        c.post("/brief")
        c.post("/research/commission", data={"study": gone + ["MR-09"]})
        want = ["MR-09"] if on else gone + ["MR-09"]
        assert db.submission(con, 5, T)["12.1"] == want
        bill = lambda codes: service._month_need(con, T, 5, {"12.1": codes})[0]["spend"]
        assert (bill(gone) == bill([])) is bool(on)
        assert ("eighteen studies" in c.get("/brief").data.decode()) is bool(on)


# --- Repeatable ---------------------------------------------------------------------

def test_the_same_seed_repeats_with_mr12_bought_and_both_drawn_events(monkeypatch):
    monkeypatch.setattr(m02_events, "SCHEDULED", SCHEDULED)
    monkeypatch.setattr(m02_events, "STOCHASTIC", [(r[0], 0.6, 1, *r[3:]) for r in STOCHASTIC])

    def once():
        p, w = _world(12, {t: _buy(["MR-12"]) for t in ("team_01", "team_03")})
        seen = {e for h in w.teams[T].history for e in h["events"]}
        assert {"EV-20", "EV-22"} <= seen and w.teams[T].reports[5]["MR-12"]["basis"]
        return json.dumps([(t.history, t.reports, scoring.final_score(t, p, w.teams))
                           for t in w.teams.values()], sort_keys=True, default=str)
    assert once() == once()
