"""Engine 2.17.0: refusals follow the store's rating, most shoppers pay on delivery,
and a store that refuses cash on delivery loses three orders in four."""
import copy
import io
import json
import sqlite3
import types

import pytest
from openpyxl import load_workbook

from ecomsim import allocation, bootstrap, cod, params as P, report, scoring, workbook
from ecomsim.engine import run_game, run_round
from ecomsim.web import db, service

ON = {"category_pools": 1, "positioning_rules": 1, "profit_scoring": 1, "engine_repairs": 1,
      "cod_rules": 1, "n_teams": 4}
OPEN = {c: {"enabled": True, "unlock_round": 1}
        for c in ("1.2", "3.9", "4.1", "9.1", "9.2", "9.3", "9.4", "9.5", "10.1", "10.5")}
# Packs, the marketplace and an online discount, so an account that is only
# right for orders x a typical basket shows.
SHOP = {"9.2": 0.06, "1.2": {"SKU-06": {"price": 1500}, "SKU-11": {}}, "4.1": "on"}


def _params(**over):
    return P.load({**ON, **over})


def _world(p, run_id="cod"):
    w = bootstrap.new_world(p, run_id=run_id)
    w.full_costs = True
    return w


def _month(w, p, **teams):
    return run_round(w, p, {t: {**SHOP, **teams.get(t, {})} for t in w.teams},
                     decision_overrides=OPEN)


def _play(months=3, p=None, run_id="cod", **teams):
    """(params, world, each month's ctx)."""
    p = p or _params()
    w = _world(p, run_id)
    return p, w, [_month(w, p, **teams) for _ in range(months)]


def _pair(w, p, tid, **decisions):
    """The same month twice from the same world: cash on delivery on, then off."""
    out = []
    for choice in ("on", "off"):
        twin = copy.deepcopy(w)
        out.append((twin, _month(twin, p, **{tid: {**decisions, "9.1": choice}})))
    return out


# --- The switch ---------------------------------------------------------------------

def test_the_switch_is_off_for_the_bare_engine_and_leaves_no_trace():
    p = P.load()
    w = bootstrap.new_world(p, run_id="off")
    assert p["cod_rules"] == 0 and w.cod_rules is False
    ctx = run_round(w, p, {"team_01": {"9.1": "off"}})
    assert "cod" not in w.teams["team_01"].history[-1]
    assert not {"cod_moves", "ship_keep", "refusal", "collected"} & set(ctx)
    assert ctx["rto_rate"]["team_02"] == pytest.approx(p["rto_base"], rel=0.2)


def test_the_rules_need_the_engine_repairs():
    p = _params(engine_repairs=0)
    w = bootstrap.new_world(p, run_id="x")
    assert w.cod_rules is False
    assert bootstrap.new_world(p, run_id="x", engine_repairs=False, cod_rules=True).cod_rules is False
    w.cod_rules = True                       # set by hand: still not active
    assert "cod" not in run_round(w, p, {}) and not cod.active(w)


@pytest.mark.parametrize("played,repairs,expected", [(0, 1, 1), (0, 0, 0), (2, 1, 0), (2, 0, 0)])
def test_only_games_not_yet_started_on_the_repairs_get_the_rules(tmp_path, played, repairs, expected):
    path = tmp_path / "g.db"
    db.init(path, "G", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    assert db.cod_rules(con) is True
    with con:
        con.execute("UPDATE game SET round = ?, engine_repairs = ?, cod_rules = NULL",
                    (played, repairs))
        db.migrate(con)
    assert db.game(con)["cod_rules"] == expected and db.cod_rules(con) is bool(expected)
    with con:
        con.execute("UPDATE game SET cod_rules = 1, engine_repairs = 0")
    assert db.cod_rules(con) is False


def test_an_archive_without_the_column_opens_without_the_rules(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "G", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    with con:
        con.execute("ALTER TABLE game DROP COLUMN cod_rules")
    con.close()
    old = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    assert db.cod_rules(old) is False


def test_new_web_games_play_the_rules(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "G", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    db.set_game(con, open_round=1)
    service.process_round(con)
    w = db.load_world(con)
    assert w.cod_rules and w.engine_repairs
    # The decision form opens with 3% off for paying online.
    assert all(t.history[-1]["cod"]["cod_share"] == pytest.approx(0.85 - 2.4 * 0.03)
               for t in w.teams.values())
    with con:
        con.execute("UPDATE game SET cod_rules = 0")
    db.new_game(con, path, "Next", 2, 12, "going_concern", False)
    assert db.cod_rules(con) is True


# --- Refusals -----------------------------------------------------------------------

def _rate(rating, p, basket=None, days=None, sla=1.0, mult=1.0):
    return cod.refusal(rating, basket or p["refusal_basket_ref"],
                       p["refusal_days_ref"] if days is None else days, sla, mult, p)["rate"]


def test_refusals_follow_the_rating():
    p = _params()
    assert _rate(3.5, p) == pytest.approx(0.190, abs=5e-4)
    assert _rate(4.1, p) == pytest.approx(0.146, abs=5e-4)
    assert _rate(4.6, p) == pytest.approx(0.110, abs=5e-4)
    rates = [_rate(r / 10, p) for r in range(30, 51)]
    assert rates == sorted(rates, reverse=True)


def test_dear_baskets_slow_couriers_and_late_parcels_raise_refusals():
    p = _params()
    base = _rate(4.1, p)
    assert _rate(4.1, p, basket=4500) > base > _rate(4.1, p, basket=2000)
    assert _rate(4.1, p, days=5) > base > _rate(4.1, p, days=2)
    assert _rate(4.1, p, sla=0.8) > base


def test_refusals_stay_in_the_band_and_only_an_event_leaves_it():
    p = _params()
    for rating in (1.0, 3.0, 3.5, 4.1, 4.6, 5.0):
        for basket in (1, 800, 3000, 9000, 60000):
            for days in (1.0, 3.31, 7.0):
                for sla in (0.0, 0.6, 1.0):
                    usual = _rate(rating, p, basket, days, sla)
                    assert 0.10 <= usual <= 0.20
                    assert usual <= _rate(rating, p, basket, days, sla, 1.5) <= 0.25


def test_the_default_couriers_leave_refusals_alone():
    from ecomsim.modules import m10_fulfilment as m10
    p = _params()
    days = sum(s * float(m10.courier(p, c)["avg_days"]) for c, s in m10.DEFAULT_MIX.items())
    assert days == pytest.approx(p["refusal_days_ref"])


def test_every_refusal_in_a_played_game_is_in_the_band():
    from strategies.archetypes import ARCHETYPES
    names, p = sorted(ARCHETYPES), _params(n_teams=10)
    months = []
    for first in range(0, len(names), 10):
        w = _world(p, f"band {first}")
        plays = dict(zip(w.teams, (names[first:] + names)[:10]))
        run_game(w, p, strategy=lambda wo, r, t: ARCHETYPES[plays[t]](wo, r, t, 0.5), rounds=12)
        months += [h["cod"] | {"rto": h["rto_rate"]} for t in w.teams.values() for h in t.history]
    assert any(m["cod_share"] > 0 for m in months)
    for m in months:
        r = m["refusal"]
        if m["cod_share"] > 0:
            assert m["rto"] == r["rate"]
            assert 0.10 <= r["usual"] <= 0.20 and r["rate"] <= 0.25
            assert r["event"] > 1 or r["rate"] == r["usual"]
        else:
            assert m["rto"] == 0


def test_the_event_raises_refusals_and_then_goes():
    p = _params()
    got = [cod.refusal(4.1, 3000, p["refusal_days_ref"], 1.0, m, p) for m in (1.0, 1.5)]
    assert got[1]["rate"] == pytest.approx(1.5 * got[0]["rate"])
    assert got[1]["usual"] == got[0]["usual"]
    assert _rate(3.5, p, mult=1.5) == pytest.approx(0.25)


def test_service_changes_refusals_only_through_next_months_rating():
    p = _params()
    w = _world(p)
    for _ in range(3):
        _month(w, p)
    twins = []
    for agents in (1, 9):
        x = copy.deepcopy(w)
        now = _month(x, p, team_01={"10.1": agents})["refusal"]["team_01"]["rate"]
        rating = x.teams["team_01"].rating
        then = _month(x, p)["refusal"]["team_01"]
        assert then["rating_value"] == rating
        twins.append((now, rating, then["rate"]))
    (a, ra, a2), (b, rb, b2) = twins
    assert a == b and ra < rb and a2 > b2


def test_the_online_discount_moves_the_share_and_not_the_rate():
    p = _params()
    w = _world(p)
    _month(w, p)
    low, high = (_month(copy.deepcopy(w), p, team_01={"9.2": d, "4.1": "off"}) for d in (0.0, 0.10))
    # The same basket, couriers and rating; lateness does not bind here.
    assert low["refusal"]["team_01"]["sla"] == high["refusal"]["team_01"]["sla"]
    assert low["rto_rate"]["team_01"] == pytest.approx(high["rto_rate"]["team_01"])
    assert low["cod_share"]["team_01"] == pytest.approx(0.85)
    assert high["cod_share"]["team_01"] == pytest.approx(0.61)
    assert (high["refused"]["team_01"]["cod"] / high["orders"]["team_01"]
            < low["refused"]["team_01"]["cod"] / low["orders"]["team_01"])


def test_a_failing_gateway_costs_only_online_payers():
    p = _params()
    base = cod.payment_factor(p, 0.91, 0.0)
    assert base == pytest.approx(0.91 * 1.18)            # gateway A: as before the rules
    gain = cod.payment_factor(p, 0.96, 0.0) / base
    assert gain == pytest.approx(1 + 0.15 * (0.96 / 0.91 - 1))
    assert cod.payment_factor(p, 0.96, 0.10) / cod.payment_factor(p, 0.91, 0.10) > gain


# --- Cash on delivery switched off --------------------------------------------------

LIMITS = {"demand": {}, "visits": {"3.1": 0, "3.2": 0, "3.4": 0, "3.9": 0}, "stock": {}}


@pytest.mark.parametrize("limit", LIMITS)
@pytest.mark.parametrize("discount", [0.0, 0.10])
@pytest.mark.parametrize("rating", [3.5, 4.6])
@pytest.mark.parametrize("listing", ["off", "basic"])
def test_switching_it_off_loses_three_orders_in_four(limit, discount, rating, listing):
    p = _params()
    w = _world(p)
    _month(w, p)
    team = w.teams["team_01"]
    team.rating = rating
    if limit == "stock":
        team.inventory = {c: u * 0.05 for c, u in team.inventory.items()}
        team.open_pos = []
    extra = {"3.1": 3_000_000, "3.2": 2_000_000} if limit != "visits" else {}
    for gateway in ("A", "C"):
        (_, on), (_, off) = _pair(w, p, "team_01", **{
            "9.2": discount, "4.1": listing, "9.3": gateway, **LIMITS[limit], **extra})
        m = off["cod_moves"]["team_01"]
        placed = off["orders_before_cod"]["team_01"]
        assert placed > 0 and off["orders"]["team_01"] <= 0.25 * placed + 1e-9
        assert m["lost"] >= 0.75 * placed - 1e-9
        # And against the same month with cash on delivery on.
        assert placed == pytest.approx(on["orders_before_cod"]["team_01"])
        assert off["orders"]["team_01"] <= 0.25 * on["orders"]["team_01"] + 1e-9
        if limit == "stock":
            assert on["binding_constraint"]["team_01"] == "stock_out"
        elif limit == "visits":
            assert on["binding_constraint"]["team_01"] == "under_marketing"


def test_a_weak_gateway_keeps_fewer_still():
    p = _params()
    w = _world(p)
    _month(w, p)
    (_, _), (_, ctx) = _pair(w, p, "team_01", **{"9.3": "B"})
    assert ctx["ship_keep"]["team_01"] == pytest.approx(0.25 * 0.84 / 0.91)


@pytest.mark.parametrize("pools", [1, 0])
def test_the_shoppers_lost_are_all_accounted_for(pools):
    p = _params(category_pools=pools, positioning_rules=pools)
    w = _world(p)
    _month(w, p)
    w.teams["team_03"].inventory = {
        c: u * 0.05 for c, u in w.teams["team_03"].inventory.items()}        # no stock to take them
    ctx = _month(w, p, team_01={"9.1": "off"}, team_02={"9.1": "off", "4.1": "off"})
    moves = ctx["cod_moves"]
    for m in moves.values():
        assert m["lost"] == pytest.approx(m["to_teams"] + m["to_rivals"] + m["left"], abs=0.01)
        assert min(m.values()) >= -1e-9
    assert moves["team_01"]["to_teams"] > 0 and moves["team_01"]["to_rivals"] > 0
    gained = sum(m["gained_own"] + m["gained_marketplace"] for m in moves.values())
    assert gained == pytest.approx(sum(m["to_teams"] for m in moves.values()), abs=0.01)
    for t in ("team_01", "team_02"):
        assert moves[t]["gained_own"] == moves[t]["gained_marketplace"] == 0
    for t in w.teams:
        assert ctx["orders"][t] <= ctx["stock_capacity"][t] + 1e-6
        own = ctx["orders_reoffered"][t] + moves[t]["gained_own"]
        assert own <= max(ctx["traffic_capacity"][t], ctx["orders_reoffered"][t]) + 1e-6
        assert ctx["orders"][t] == pytest.approx(
            ctx["orders_before_cod"][t] - moves[t]["lost"]
            + moves[t]["gained_own"] + moves[t]["gained_marketplace"])


def test_switching_it_off_scales_every_marketplace_figure_once():
    p = _params()
    w = _world(p)
    for _ in range(3):
        _month(w, p)
    (_, on), (_, off) = _pair(w, p, "team_01", **{"4.1": "basic"})
    keep = off["ship_keep"]["team_01"]
    assert on["mp_repeat_orders"]["team_01"] > 0
    for f in ("mp_orders", "mp_new_orders", "mp_repeat_orders", "mp_demand", "sellable", "orders"):
        assert off[f]["team_01"] == pytest.approx(keep * on[f]["team_01"]), f
    assert off["repeat_demand"]["team_01"] == on["repeat_demand"]["team_01"]
    assert off["service_level"]["team_01"] == pytest.approx(on["service_level"]["team_01"])


def test_repeat_customers_are_lost_in_step_with_new_ones():
    p = _params()
    w = _world(p)
    for _ in range(4):
        _month(w, p)
    for listing in ("off", "basic"):
        (a, on), (b, off) = _pair(w, p, "team_01", **{"4.1": listing})
        share = [x.teams["team_01"].history[-1]["repeat_order_share"] for x in (a, b)]
        assert 0 < share[0] < 1 and share[1] == pytest.approx(share[0], abs=0.01)


def test_switching_it_back_on_restores_orders_in_the_month():
    p = _params()
    w = _world(p)
    for _ in range(3):
        _month(w, p)
    away = copy.deepcopy(w)
    _month(away, p, team_01={"9.1": "off"})
    ctx = _month(away, p, team_01={"9.1": "on"})
    t = "team_01"
    assert ctx["ship_keep"][t] == 1.0 and ctx["cod_moves"][t]["lost"] == 0
    assert ctx["orders_own"][t] == pytest.approx(min(
        ctx["potential"][t], ctx["traffic_capacity"][t], ctx["stock_capacity"][t]))
    off = away.teams[t].history[-2]["orders"]
    assert away.teams[t].history[-1]["orders"] > 3 * off


def test_orders_lost_with_cash_on_delivery_are_not_blamed_on_price():
    p = _params()
    w = _world(p)
    for _ in range(3):
        _month(w, p)
    (a, _), (b, off) = _pair(w, p, "team_01", **{"2.2": 0.0})
    views = [x.teams["team_01"].history[-1].get("price_view") for x in (a, b)]
    assert views[0] and views[1]
    lost = [v["orders_lost"] for v in views]
    assert lost[1] <= lost[0] + 1e-6


def test_every_store_earns_less_without_it():
    for run in ("a", "b"):
        p = _params()
        ends = []
        for choice in ("on", "off"):
            w = _world(p, run)
            for _ in range(12):
                _month(w, p, team_01={"9.1": choice})
            team = w.teams["team_01"]
            ends.append((sum(h["ebitda"] for h in team.history),
                         scoring.final_score(team, p, w.teams)["total"]))
        assert ends[1][0] < ends[0][0] and ends[1][1] < ends[0][1]


# --- Stock and money ----------------------------------------------------------------

def _cost(units):
    return sum(v["cost"] for v in units.values())


MIXED = {"team_01": {"9.1": "off"}, "team_02": {"9.2": 0.0, "9.4": "calls", "9.5": "on"},
         "team_03": {"9.3": "C", "9.4": "whatsapp"}}


def test_every_unit_shipped_is_kept_restocked_or_written_off():
    p, w, months = _play(5, **MIXED)
    for ctx in months:
        for tid in w.teams:
            pnl, parcels = ctx["pnl"][tid], ctx["parcels"][tid]
            lost = _cost(parcels["refused"]) + _cost(parcels["failed"])
            back = _cost(ctx["returned_units"][tid])
            assert pnl["cogs"] + pnl["write_off"] + p["rto_recovery"] * lost \
                + p["resell_rate"] * back == pytest.approx(ctx["cogs"][tid])
            refused = sum(ctx["refused"][tid].values())
            assert ctx["rto_orders"][tid] == pytest.approx(refused)
            assert ctx["delivered"][tid] + refused + ctx["failed_orders"][tid] == pytest.approx(
                ctx["orders"][tid])


def test_stock_reconciles_by_product():
    p, w, _ = _play(6, **MIXED)
    for team in w.teams.values():
        for h in team.history:
            for line in h["stock"]:
                back = line["returned"]
                assert line["open"] + line["received"] + back - line["sold"] \
                    - line["to_supplier"] == pytest.approx(line["close"], abs=0.5), line


def test_fees_and_receipts_follow_the_money_accepted():
    p, w, months = _play(4, **MIXED)
    from ecomsim import marketplace
    for ctx in months:
        for tid in w.teams:
            pnl, d = ctx["pnl"][tid], ctx["resolved"][tid]
            off, n = float(d.get("9.2", 0) or 0), ctx["orders"][tid]
            shelf = sum(v["value"] for v in ctx["sku_sales"][tid].values()) / n
            ok, share = ctx["courier_success"][tid], ctx["cod_share"][tid]
            cash = n * ok * share * shelf * (
                1 - ctx["rto_rate"][tid] * ctx["screen"][tid]["refused_basket"])
            upfront = ctx["screen"][tid]["upfront"]      # advances are paid online
            at_door = cash * (1 - upfront)
            online = n * ok * (1 - share) * (1 - p["prepaid_refusal"]) * shelf * (1 - off) + cash * upfront
            # Accepted value is what net revenue is before customers send goods back.
            assert pnl["net_revenue"] + pnl["returns_value"] == pytest.approx(at_door + online)
            own = pnl["net_revenue"] * (1 - marketplace.order_share(ctx, tid))
            part = online / (at_door + online)
            assert pnl["gateway"] == pytest.approx(own * part * p["gateway_fee"])
            assert pnl["cod_fee"] == pytest.approx(own * (1 - part) * p["cod_handling_fee"])
            assert ctx["collected"][tid]["online"] == pytest.approx(part)


def test_receipts_add_up_to_the_money_accepted():
    """Over a run that ends, what was collected and is still owed is net revenue."""
    p = _params()
    w = _world(p)
    opened = {t: sum(x.receivables.values()) for t, x in w.teams.items()}
    got = dict.fromkeys(w.teams, 0.0)
    due = dict.fromkeys(w.teams, 0.0)
    for _ in range(5):
        ctx = _month(w, p, **MIXED)
        for t in w.teams:
            got[t] += ctx["cash_flow"][t]["receipts"]
            due[t] += ctx["pnl"][t]["net_revenue"]
    for t, x in w.teams.items():
        owed = sum(v for r, v in x.receivables.items() if r > w.round)
        assert got[t] + owed == pytest.approx(due[t] + opened[t])


def test_report_and_workbook_agree_with_the_accounts(tmp_path):
    p, w, _ = _play(4, **MIXED)
    for tid in ("team_01", "team_02"):
        team = w.teams[tid]
        book = load_workbook(io.BytesIO(workbook.build(team, p, "T", w.round)), data_only=True)
        rows = {r[0]: r[1:5] for r in book["P&L"].iter_rows(values_only=True) if r[0]}
        for i, h in enumerate(team.history):
            pnl = h["pnl"]
            assert rows["Refused at the door (RTO)"][i] == pytest.approx(-pnl["rto_value"], abs=0.5)
            for label, key in (("Gross revenue", "gross_revenue"), ("Net revenue", "net_revenue"),
                               ("Contribution", "contribution"), ("EBITDA", "ebitda")):
                assert rows[label][i] == pytest.approx(pnl[key], abs=0.5), label
            assert rows["Confirming cash-on-delivery orders"][i] == pytest.approx(
                -pnl["order_checks"], abs=0.5)
        report.render(team, w.round, tmp_path / tid)
        page = " ".join(f.read_text() for f in (tmp_path / tid).rglob("*.html"))
        for key in ("net_revenue", "ebitda"):
            assert report._fmt(team.history[-1]["pnl"][key], "pkr") in page
        assert report._fmt(team.history[-1]["rto_rate"], "pct1") in page


def test_the_opening_cash_owed_is_on_the_new_share():
    new = bootstrap.new_team(_params(), "t", True, cod_rules=True)
    old = bootstrap.new_team(_params(), "t", True)
    assert new.cod_receivable / old.cod_receivable == pytest.approx(0.85 / 0.62)


# --- Checks before shipping (9.4 and 9.5) ---------------------------------------------

CHECKS = [{"9.4": a, "9.5": b} for a in ("none", "whatsapp", "calls") for b in ("off", "on")]


def _checked(w, p, rating=None, **choice):
    twin = copy.deepcopy(w)
    if rating:
        twin.teams["team_01"].rating = rating
    return twin, _month(twin, p, team_01=choice)


def _started(months=2, p=None):
    p = p or _params()
    w = _world(p)
    for _ in range(months):
        _month(w, p)
    return p, w


@pytest.mark.parametrize("choice", CHECKS)
@pytest.mark.parametrize("rating", [3.5, 4.1, 4.6])
def test_every_order_placed_is_shipped_caught_or_lost(choice, rating):
    p, w = _started()
    for listing in ("off", "basic"):
        _, ctx = _checked(w, p, rating, **{"4.1": listing}, **choice)
        c, t = ctx["screen"]["team_01"], "team_01"
        assert c["cod_placed"] == pytest.approx(
            c["cod_shipped"] + (c["caught"] - c["converted"]) + c["lost_good"])
        assert ctx["orders"][t] == pytest.approx(
            ctx["orders_before_cod"][t] - c["stopped"] - c["lost_good"])
        assert ctx["orders"][t] * ctx["cod_share"][t] == pytest.approx(c["cod_shipped"])
        # Everyone who would have refused is caught or refuses at the door.
        before, rate = ctx["refusal"][t]["unchecked"], ctx["refusal"][t]["rate"]
        if choice != CHECKS[0]:
            assert rate * c["cod_shipped"] == pytest.approx(c["cod_placed"] * before - c["caught"])
        else:
            assert rate == before and c["stopped"] == c["lost_good"] == c["cost"] == 0
        assert p["refusal_floor"] <= ctx["refusal"][t]["usual"] <= before


def test_checks_scale_every_marketplace_figure_once():
    p, w = _started(3)
    _, a = _checked(w, p, **{"4.1": "basic"})
    _, b = _checked(w, p, **{"4.1": "basic", "9.4": "calls", "9.5": "on"})
    scale = b["screen"]["team_01"]["scale"]
    assert 0.8 < scale < 1 and b["ship_keep"]["team_01"] == scale
    for f in (*cod.MP_FIELDS, "sellable", "orders"):
        assert b[f]["team_01"] == pytest.approx(scale * a[f]["team_01"]), f


def test_calls_stop_more_refusals_than_messages():
    p, w = _started()
    got = [_checked(w, p, 3.5, **{"9.4": how})[1] for how in ("none", "whatsapp", "calls")]
    rates = [c["rto_rate"]["team_01"] for c in got]
    assert rates[0] > rates[1] > rates[2]
    costs = [c["pnl"]["team_01"]["order_checks"] for c in got]
    placed = got[0]["screen"]["team_01"]["cod_placed"]
    assert costs == pytest.approx([0, 5 * placed, 10 * placed])


def test_an_advance_stops_large_orders_so_the_basket_shrinks():
    p, w = _started()
    _, off = _checked(w, p)
    _, on = _checked(w, p, **{"9.5": "on"})
    big = on["screen"]["team_01"]["large"]
    assert 0 < big < 0.5 and on["screen"]["team_01"]["basket"] < 1
    assert on["aov"]["team_01"] < off["aov"]["team_01"]
    assert on["collected"]["team_01"]["online"] > off["collected"]["team_01"]["online"]
    # A weak store loses more good customers by asking.
    lost = [_checked(w, p, r, **{"9.5": "on"})[1]["screen"]["team_01"] for r in (3.5, 4.6)]
    assert lost[0]["lost_good"] / lost[0]["cod_placed"] > lost[1]["lost_good"] / lost[1]["cod_placed"]


def test_large_orders_caught_were_never_going_to_be_paid_for():
    """Follow the value of every cash-on-delivery order, in average orders placed.
    Accepted: good orders, less those lost, plus those caught that became sales."""
    p, w = _started()
    for how in ("none", "calls"):
        for rating in (3.5, 4.1):
            _, ctx = _checked(w, p, rating, **{"9.4": how, "9.5": "on"})
            c, ref, n = ctx["screen"]["team_01"], ctx["refusal"]["team_01"], ctx["orders"]["team_01"]
            size = cod._large(ref["typical_basket"], p)[1] / c["large"]     # a large order
            raw = ref["raw"] * (1 - p["confirm_catch_calls"] * (how == "calls"))
            first = ref["unchecked"] - cod.banded(raw, ref["event"], p)[1]
            first *= c["caught"] / (ref["unchecked"] - ref["rate"])          # caught by the call
            second = c["caught"] - first                                    # by the advance
            good = c["cod_placed"] * (1 - ref["unchecked"])
            lost = good * p["confirm_loss_calls"] * (how == "calls")
            accepted = (good - lost - (c["lost_good"] - lost) * size
                        + first * p["confirm_conversion_calls"] * (how == "calls")
                        + second * p["advance_conversion"] * size)
            refused = ref["rate"] * c["cod_shipped"] * c["refused_basket"] * c["basket"]
            online = n - c["cod_shipped"]
            assert n * c["basket"] - online - refused == pytest.approx(accepted)
            # The refusals left are smaller than the orders placed.
            assert 0 < c["refused_basket"] * c["basket"] < 1


def test_the_share_of_large_orders_matches_the_basket_spread():
    import random
    from math import exp, log
    p = _params()
    rng, s, mean = random.Random(1), p["basket_spread"], 3200.0
    draw = [exp(rng.gauss(log(mean) - s * s / 2, s)) for _ in range(200_000)]
    large = [x for x in draw if x > p["advance_bar"]]
    orders, value = cod._large(mean, p)
    assert orders == pytest.approx(len(large) / len(draw), abs=0.005)
    assert value == pytest.approx(sum(large) / sum(draw), abs=0.005)


def test_checking_orders_is_paid_for_once():
    p, w = _started()
    twin, ctx = _checked(w, p, **{"9.4": "calls"})
    t, pnl = "team_01", ctx["pnl"]["team_01"]
    assert pnl["fulfilment"] == pytest.approx(
        pnl["pick_pack"] + pnl["packaging"] + pnl["tpl"] + pnl["courier"]
        - pnl["delivery_fees"] + pnl["order_checks"])
    assert pnl["contribution"] == pytest.approx(
        pnl["gross_profit"] - pnl["fulfilment"] - pnl["rto_cost"] - pnl["return_shipping"]
        - pnl["payment_costs"] - pnl["marketing"] - pnl["commission"])
    assert ctx["cash_flow"][t]["operating"] == pytest.approx(
        pnl["fulfilment"] + pnl["rto_cost"] + pnl["return_shipping"] + pnl["payment_costs"]
        + pnl["marketing"] + pnl["commission"] + pnl["below_line"] + pnl["quality_premium"])


def test_ratings_come_together_from_a_weak_and_a_strong_start():
    p = _params()
    w = _world(p)
    a, b = w.teams["team_01"], w.teams["team_02"]
    a.rating, b.rating = 3.5, 4.6
    gaps = [b.rating - a.rating]
    for _ in range(12):
        _month(w, p)
        gaps.append(b.rating - a.rating)
    assert all(0 <= y < x for x, y in zip(gaps, gaps[1:])), gaps


def test_calls_without_people_to_make_them_lower_the_rating():
    p, w = _started()
    def rating(agents, how):
        twin = copy.deepcopy(w)
        for _ in range(3):
            _month(twin, p, team_01={"10.1": agents, "9.4": how})
        return twin.teams["team_01"].rating
    assert rating(3, "calls") < rating(3, "none")
    assert rating(12, "calls") > rating(12, "none")


def test_checks_do_nothing_without_cash_on_delivery():
    p, w = _started()
    base = None
    for choice in CHECKS:
        twin, ctx = _checked(w, p, **{"9.1": "off"}, **choice)
        h = {k: v for k, v in twin.teams["team_01"].history[-1].items() if k != "decisions"}
        base = base or h
        assert h == base and ctx["pnl"]["team_01"]["order_checks"] == 0


def test_older_games_never_see_the_checks(tmp_path):
    p = P.load()
    w = bootstrap.new_world(p, run_id="old")
    ctx = run_round(w, p, {"team_01": {"9.4": "calls", "9.5": "on"}}, decision_overrides=OPEN)
    for t, team in w.teams.items():
        assert not {"9.4", "9.5"} & (set(ctx["resolved"][t]) | set(team.standing))
        assert "order_checks" not in team.history[-1]["pnl"]
    path = tmp_path / "g.db"
    db.init(path, "G", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    offered = lambda m: {s.code for s in service.open_decisions(con, m)} & {"9.4", "9.5"}
    book = lambda: str(service.handbook_page(con))
    assert offered(1) == set() and offered(2) == {"9.4", "9.5"}
    assert "Advance payment on large orders" in book()
    with con:
        con.execute("UPDATE game SET cod_rules = 0")
        con.execute("INSERT INTO decision_window (round, code, is_open) VALUES (2, '9.4', 1)")
    assert offered(2) == set() and offered(5) == set()      # even if a window says open
    assert "Advance payment on large orders" not in book()


def test_a_closed_check_runs_on_its_default_and_counts_only_when_open():
    p, w = _started()
    _month(w, p, team_01={"9.4": "calls", "9.5": "on"})
    ctx = _month(w, p)                       # left alone: still what was running
    assert ctx["screen"]["team_01"]["confirm"] == "calls" and ctx["screen"]["team_01"]["advance"]
    shut = {**OPEN, "9.4": {"enabled": False}, "9.5": {"enabled": False}}
    opened = ctx["decisions"]["team_01"]["open"]
    ctx = run_round(w, p, {"team_01": {"9.4": "calls", "9.5": "on"}}, decision_overrides=shut)
    assert ctx["screen"]["team_01"]["confirm"] == "none" and not ctx["screen"]["team_01"]["advance"]
    assert ctx["decisions"]["team_01"]["open"] <= opened


def test_an_unknown_check_is_refused():
    for code in cod.DECISIONS:
        assert "not one of the choices" in service.validate(code, "letters")
    assert service.validate("9.4", "calls") is None and service.validate("9.5", "on") is None


# --- Records ------------------------------------------------------------------------

def test_the_month_says_what_became_of_its_orders():
    p, w, months = _play(3, **MIXED)
    for tid, team in w.teams.items():
        c = team.history[-1]["cod"]
        json.dumps(c)
        assert c["shipped"] == pytest.approx(
            c["placed"] - c["lost"] + c["gained_own"] + c["gained_marketplace"]
            - c["checks"]["stopped"] - c["checks"]["lost_good"])
        assert c["cod_parcels"] == pytest.approx(c["shipped"] * c["cod_share"])


def test_the_allocation_workbook_shows_the_orders_lost(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "G", 3, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    for m in (1, 2, 3):
        db.submit(con, m, "team_01", {"9.1": "off", "4.1": "basic"}, "t")
        db.submit(con, m, "team_02", {"4.1": "basic", "9.4": "calls", "9.5": "on"}, "t")
        db.set_game(con, open_round=m)
        service.process_round(con)
    months, checks = service.allocation_months(con)
    assert all(ok for ok, _ in checks.values()), checks
    a = months[-1]["teams"]["team_01"]
    assert a["cod_lost"] > 0
    assert sum(m["teams"]["team_02"]["cod_gained"] for m in months) > 0
    assert a["cod_lost"] == pytest.approx(a["cod_to_teams"] + a["cod_to_rivals"] + a["cod_left"])
    for x in months[-1]["teams"].values():
        assert x["orders"] == pytest.approx(
            x["own"] + x["reoffered"] + x["marketplace"] - x["cod_lost"] + x["cod_gained"]
            - x["cod_stopped"])
    assert months[-1]["teams"]["team_02"]["cod_stopped"] > 0
    data, _ = service.allocation_workbook(con)
    book = load_workbook(io.BytesIO(data))
    cells = {c for s in book for row in s.iter_rows(values_only=True) for c in row}
    assert {name for _, name, _ in allocation.COD_COLUMNS} <= cells


def test_the_same_seed_gives_the_same_results():
    def record():
        _, w, _ = _play(6, run_id="same", **MIXED)
        return json.dumps({t: x.history for t, x in w.teams.items()}, sort_keys=True, default=str)
    assert record() == record()
