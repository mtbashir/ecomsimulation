"""Shopper budgets: items per order follow the range, in games on the positioning rules."""
import io

import pytest

from ecomsim import (assortment, bootstrap, debrief, delivery, founding as F, mix,
                     params as P, workbook)
from ecomsim.engine import run_round
from ecomsim.modules import m16_research
from ecomsim.web import db, service

PARAMS = P.load()
ALL = [s["code"] for s in PARAMS.skus]
CATEGORY = {s["code"]: str(s["category"]) for s in PARAMS.skus}
LAUNDRY, SERUM, FACEWASH = "SKU-17", "SKU-03", "SKU-01"
HOMECARE = [c for c in ALL if CATEGORY[c] == "homecare"]


def _params(rules=1, **over):
    return P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 4, **over})


def _world(p, ranges=None, run_id="budget"):
    w = bootstrap.new_world(p, run_id=run_id)
    for team, codes in zip(w.teams.values(), ranges or []):
        team.active_skus, team.basket_factor = list(codes), None
    return w


def _play(months=3, ranges=None, decisions=None, rules=1, **over):
    p = _params(rules, **over)
    w = _world(p, ranges)
    ctx = None
    for _ in range(months):
        ctx = run_round(w, p, {"team_01": dict(decisions or {})})
    return p, w, ctx


def _without(*codes):
    return [c for c in ALL if c not in codes]


def _order_value(codes, category, budget):
    """Catalogue value of a typical order in one category at a store selling `codes`."""
    w = {c: v for c, v in mix.market_units(PARAMS)[category].items() if c in codes}
    price = sum(v * float(PARAMS.sku(c)["list_price"]) for c, v in w.items()) / sum(w.values())
    return mix.store_basket(codes, PARAMS, budget)[category] * price


# --- The rule -----------------------------------------------------------------------

def test_a_full_range_sells_the_usual_items_exactly():
    assert mix.store_basket(ALL, PARAMS, 1.0) == mix.category_basket(PARAMS)
    # and a category the store does not carry is left alone
    only = mix.store_basket([LAUNDRY], PARAMS, 1.0)
    assert only["skincare"] == mix.category_basket(PARAMS)["skincare"]


def test_laundry_alone_sells_fewer_items_worth_the_same():
    usual = mix.category_basket(PARAMS)["homecare"]
    assert mix.store_basket([LAUNDRY], PARAMS, 1.0)["homecare"] / usual == pytest.approx(
        0.615, abs=0.001)
    cheap = [c for c in HOMECARE if c != LAUNDRY]
    assert mix.store_basket(cheap, PARAMS, 1.0)["homecare"] > usual
    for codes in ([LAUNDRY], cheap):
        assert _order_value(codes, "homecare", 1.0) == pytest.approx(
            _order_value(ALL, "homecare", 1.0))
    assert _order_value([LAUNDRY], "homecare", 0.0) > 1.5 * _order_value(ALL, "homecare", 0.0)


def test_expected_shares_agree_with_the_basket():
    """A category's units move by its budget; the split inside it does not."""
    codes = _without(FACEWASH, "SKU-15", "SKU-16", "SKU-18")
    off, on = (mix.expected_shares(codes, PARAMS, True, k) for k in (0.0, 1.0))
    assert sum(on.values()) == pytest.approx(1.0)
    lift = {cat: mix.store_basket(codes, PARAMS, 1.0)[cat] / b
            for cat, b in mix.category_basket(PARAMS).items()}
    k = on[SERUM] / off[SERUM] / lift["skincare"]
    for c in codes:
        assert on[c] / off[c] == pytest.approx(k * lift[CATEGORY[c]])


# --- Games without it ---------------------------------------------------------------

def test_strength_zero_sells_the_usual_items_whatever_the_range():
    p, w, _ = _play(ranges=[_without(FACEWASH), _without(SERUM)], shopper_budget=0)
    for team in w.teams.values():
        assert team.shopper_budget == 0
        assert all("shopper_budget" not in h for h in team.history)
    for codes in (_without(FACEWASH), [LAUNDRY], ALL):
        assert mix.store_basket(codes, p, 0.0) == mix.category_basket(p)


def test_games_off_the_positioning_rules_ignore_the_strength():
    """Full histories, equal to the last digit."""
    ranges = [_without(FACEWASH), _without(SERUM)]
    for pools in (0, 1):
        on, off = (_play(ranges=ranges, rules=0, category_pools=pools, shopper_budget=k)[1]
                   for k in (1, 0))
        for tid in on.teams:
            assert on.teams[tid].history == off.teams[tid].history
            assert on.teams[tid].shopper_budget == 0
            assert "shopper_budget" not in on.teams[tid].history[-1]


def test_a_world_saved_before_the_rule_reads_zero():
    import pickle
    team = next(iter(_world(_params()).teams.values()))
    del team.__dict__["shopper_budget"]
    assert pickle.loads(pickle.dumps(team)).shopper_budget == 0.0


# --- The market ---------------------------------------------------------------------

def _mr01(months, k):
    ranges = [_without(FACEWASH), _without(SERUM), _without(LAUNDRY)]
    p, w, ctx = _play(months, ranges, shopper_budget=k)
    return (ctx["share_detail"]["category_pools"],
            m16_research._category_sizes(w, p, ctx, "team_01"))


def test_mr01_and_category_orders_do_not_depend_on_the_strength():
    """Month 1: both games open on the same market, so the orders compare directly."""
    assert _mr01(1, 1) == _mr01(1, 0)


@pytest.mark.parametrize("months", [2, 4])
def test_mr01_describes_the_market_in_later_months_too(months):
    """Stores have traded apart by now, so the number of orders differs; how they
    split by category, and the items and order value MR-01 reports, do not."""
    (on, a), (off, b) = _mr01(months, 1), _mr01(months, 0)
    for cat in off:
        assert on[cat] / sum(on.values()) == pytest.approx(off[cat] / sum(off.values()))
    rows = [{r["category"]: r for r in x["categories"]} for x in (a, b)]
    for cat, r in rows[0].items():
        assert r["items"] == rows[1][cat]["items"]
        assert r["share"] == pytest.approx(rows[1][cat]["share"])
        assert r["size"] / r["orders"] == pytest.approx(
            rows[1][cat]["size"] / rows[1][cat]["orders"])


def test_ranges_do_not_change_what_the_market_spends():
    """A field of dear ranges and a field of cheap ones: as many contested orders."""
    dear, cheap = [], []
    for cat in dict.fromkeys(CATEGORY.values()):
        lines = sorted((c for c in ALL if CATEGORY[c] == cat),
                       key=lambda c: float(PARAMS.sku(c)["list_price"]))
        half = len(lines) // 2
        cheap += lines[:half]
        dear += lines[-half:]
    orders = [_play(3, [codes] * 4, events_enabled=0)[2]["share_detail"]["orders"]
              for codes in (dear, cheap)]
    assert orders[0] == pytest.approx(orders[1], rel=0.05)


# --- Range changes and stock --------------------------------------------------------

def test_dropping_a_line_moves_items_per_order_that_month_and_a_pending_one_does_not():
    def month_three(change, k=1):
        p = _params(events_enabled=0, shopper_budget=k)
        w = _world(p, [_without("SKU-15", "SKU-20", "SKU-13")])
        w.range_changes = True
        for m in (1, 2, 3):
            run_round(w, p, {"team_01": {"1.3": change}} if m == 3 else {})
        return w
    p = _params(events_enabled=0)
    same, drop, add = (month_three(x) for x in (
        {}, {"drop": [FACEWASH]}, {"add": ["SKU-15"]}))
    upo = [mix.units_per_order(w.teams["team_01"], p) for w in (same, drop, add)]
    assert upo[1] < 0.985 * upo[0]
    # Without the budget the same change moves only the mix of categories.
    flat = [mix.units_per_order(month_three(x, 0).teams["team_01"], p)
            for x in ({}, {"drop": [FACEWASH]})]
    assert upo[1] / upo[0] < flat[1] / flat[0] - 0.015
    assert add.teams["team_01"].pending_lines and "SKU-15" not in add.teams["team_01"].active_skus
    assert upo[2] == pytest.approx(upo[0], rel=0.005)
    run_round(add, p, {})                       # it lands and goes on sale
    run_round(same, p, {})
    assert "SKU-15" in add.teams["team_01"].active_skus
    assert (mix.units_per_order(add.teams["team_01"], p)
            > 1.01 * mix.units_per_order(same.teams["team_01"], p))


def test_running_out_of_a_cheap_line_does_not_change_the_factor():
    p, w, ctx = _play(1)
    team = w.teams["team_01"]
    before = mix.basket_factor(team, p, ctx), mix.category_shares(team, p, ctx)
    team.inventory[FACEWASH] = 0.0
    assert (mix.basket_factor(team, p, ctx), mix.category_shares(team, p, ctx)) == before


# --- Everything that plans stock reads the same rule --------------------------------

def test_opening_stock_launch_order_and_first_listing_agree():
    p = _params()
    w = _world(p)
    team = w.teams["team_01"]
    assert team.shopper_budget == 1.0, "set when the world is built, before month 1"
    f = F.Founding.default(p)
    F.apply(f, team, p)
    shares = mix.expected_shares(f.assortment, p, True, 1.0)
    stock = sum(team.inventory.values())
    order = team.open_pos[0]["units"]
    alloc, cost = F.launch_order(f, p, pools=True, budget=1.0)
    for c in f.assortment:
        assert team.inventory[c] / stock == pytest.approx(shares[c])
        assert order[c] == pytest.approx(alloc[c])
    assert team.launch_order["cost"] == pytest.approx(cost)
    base = p["baseline_team_revenue"] / p["aov_base"]
    assert sum(alloc.values()) == pytest.approx(base * mix.units_per_order(team, p))
    new = next(c for c in ALL if c not in f.assortment)
    listed = assortment.listing_units(team, p, [new])[new]
    assert listed == pytest.approx(
        assortment.expected_units(team, p)
        * mix.expected_shares(f.assortment + [new], p, True, 1.0)[new])


def test_the_delivery_bar_and_the_first_buying_split_follow_the_budget():
    p = _params()
    team = _world(p).teams["team_01"]
    codes = mix.active(team, p)
    on, off = (mix.expected_shares(codes, p, True, k) for k in (1.0, 0.0))

    def basket(shares):
        return mix.units_per_order(team, p) * sum(
            s * mix.unit_net_price(team, p, {}, c) for c, s in shares.items())
    assert abs(basket(on) / basket(off) - 1) > 0.01
    assert delivery.typical_basket(team, p, {}) == pytest.approx(basket(on))
    assert not team.history, "so buying falls back to what the range should sell"
    assert on[LAUNDRY] < 0.9 * off[LAUNDRY]
    assert mix.demand_shares(team, p) == pytest.approx(on)


def _web_game(tmp_path, on=True):
    path = tmp_path / "g.db"
    pw = db.init(path, "Budget", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    if not on:
        con.execute("UPDATE game SET positioning_rules = 0")
        con.commit()
    params = service.load_params(con)
    f = F.Founding.default(params)
    f.prices = {c: F.reference_price(params.sku(c), f.tier) for c in f.assortment}
    db.save_founding(con, "team_01", service.founding_to_dict(f), "sys", submitted=True)
    return path, pw, con, params


def test_the_range_tile_quotes_the_first_order_the_engine_places(tmp_path):
    _, _, con, params = _web_game(tmp_path)
    db.set_game(con, open_round=1)
    service.process_round(con)
    team = db.load_world(con).teams["team_01"]
    others = {r["code"]: r["units"] for r in service.range_rows(con, "team_01", {})["others"]}
    flat = mix.expected_shares(team.active_skus + ["SKU-15"], params, True, 0.0)["SKU-15"]
    assert abs(others["SKU-15"] / (assortment.expected_units(team, params) * flat) - 1) > 0.01
    for c, units in others.items():
        assert units == pytest.approx(assortment.listing_units(team, params, [c])[c])


@pytest.mark.parametrize("on", [True, False])
def test_only_games_with_the_rule_explain_it(tmp_path, on):
    path, _, con, params = _web_game(tmp_path, on)
    assert service.shopper_budget(con, params) == (1.0 if on else 0.0)
    page = service.handbook_page(con)
    entries = {d["code"]: d["tradeoff"] for g in page["groups"].values() for d in g}
    help_ = next(s.help for s in service.form_decisions(con, 3) if s.code == "1.3")
    for text in (entries["1.1"], entries["1.3"], help_):
        assert ("Shoppers bring a budget" in text) is on
    assert "budget to each category" not in entries["1.5"]
    payload = _mr01(1, 1)[1] | {"seasonal_index": {1: 1.0}, "as_of_round": 1}
    found = service._finding("MR-01", payload, params, None, service.shopper_budget(con, params))
    from ecomsim.web.app import create_app
    app = create_app(path)
    with app.test_request_context():
        macro = app.jinja_env.get_template("_finding.html").module.finding
        html = str(macro(found, links=False))
    assert "Items in an order</th>" in html
    assert ("full range" in html) is on


@pytest.mark.parametrize("on", [True, False])
def test_the_setup_page_quotes_the_launch_order_the_game_places(tmp_path, on):
    from ecomsim.web.app import create_app
    path, pw, con, params = _web_game(tmp_path, on)
    app = create_app(path)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/login", data={"username": "team_01", "password": pw["team_01"]})
    c.post("/brief")
    page = c.get("/found").data.decode()
    world = service.first_world(con, params, db.game(con))
    placed = world.teams["team_01"].launch_order
    assert f"{placed['units']:,.0f} units" in page and f"{placed['cost']:,.0f}" in page
    assert ("Shoppers bring a budget" in page) is on


# --- What students read -------------------------------------------------------------

def test_the_workbook_ties_units_order_value_and_pnl():
    openpyxl = pytest.importorskip("openpyxl")
    p, w, _ = _play(2, [_without("SKU-15", "SKU-16", "SKU-18")])
    t = w.teams["team_01"]
    for h in t.history:
        assert h["shopper_budget"] == 1.0
        assert sum(r["units"] for r in h["products"]) == pytest.approx(h["units_sold"])
        assert sum(r["net_sales"] for r in h["products"]) == pytest.approx(
            h["pnl"]["net_revenue"])
    wb = openpyxl.load_workbook(io.BytesIO(workbook.build(t, p, "Test", 2)), data_only=True)
    rows = {r[0].value: [c.value for c in r[1:]]
            for s in ("KPIs", "P&L") for r in wb[s].iter_rows() if r[0].value}
    for i, h in enumerate(t.history):
        assert rows["Units sold"][i] == pytest.approx(h["units_sold"])
        assert rows["Units per order"][i] == pytest.approx(h["units_sold"] / h["orders"])
        assert rows["Contribution"][i] == pytest.approx(h["pnl"]["contribution"])
    assert any("budget" in str(v) for v in rows["Units per order"])


def test_the_debrief_reads_what_shoppers_wanted():
    p, w, _ = _play(2, [[c for c in ALL if CATEGORY[c] == "skincare" and c != FACEWASH]
                        + [LAUNDRY]])
    h = w.teams["team_01"].history[-1]
    assert h["units_sold"] < 0.9 * h["orders"] * p["units_per_order"]
    fixed = h["orders"] * p["units_per_order"]
    room = {t: x.history[-1] for t, x in w.teams.items()}

    def warned(bought):
        _, watch = debrief._observations(w.teams["team_01"], p, {"7.1": bought}, h, room, [])
        return any("of demand: stock-out risk" in line for line in watch)
    wanted = sum(r["wanted"] for r in h["products"])
    enough = round(0.6 * (wanted + fixed) / 2)     # short only of the fixed basket
    assert not warned(enough)
    assert warned(round(0.5 * wanted))


def test_the_debrief_still_warns_after_lines_ran_out():
    """Units sold fall with the empty lines; what shoppers wanted does not."""
    p = _params(events_enabled=0)
    w = _world(p)
    run_round(w, p, {})
    team = w.teams["team_01"]
    for c in team.active_skus[:5]:
        team.inventory[c] = 0.0
        for po in team.open_pos:
            po["units"].pop(c, None)
    run_round(w, p, {})
    h = team.history[-1]
    wanted = sum(r["wanted"] for r in h["products"])
    assert h["units_sold"] < 0.85 * wanted
    bought = round(0.6 * (h["units_sold"] + wanted) / 2)    # enough only for what it sold
    room = {t: x.history[-1] for t, x in w.teams.items()}
    _, watch = debrief._observations(team, p, {"7.1": bought}, h, room, [])
    assert any("of demand: stock-out risk" in line for line in watch)


def test_the_same_seed_gives_the_same_game():
    ranges = [_without(FACEWASH), _without(SERUM)]
    a, b = _play(ranges=ranges)[1], _play(ranges=ranges)[1]
    for tid in a.teams:
        assert a.teams[tid].history == b.teams[tid].history
