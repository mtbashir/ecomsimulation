"""Category demand pools (M7).

Shoppers come for a category: each category is its own pool, sized in
rupees, and a store competes only for the categories it sells. New games
run them from month 1; a game already trading keeps one shared pool unless the
instructor switches it from a month not yet run.
"""
import copy
import sys
sys.path.insert(0, "src")

import pytest

from ecomsim import bootstrap, mix, params as P
from ecomsim.engine import run_round
from ecomsim.modules.m07_share import category_weights, price_keep
from ecomsim.web import db, service

PARAMS = P.load({"n_teams": 3, "events_enabled": 0, "category_pools": 1})


def _world(pools: bool = True):
    world = bootstrap.new_world(PARAMS, run_id="pools")
    world.category_pools = pools
    return world


def _homecare_only(world, tid):
    codes = [s["code"] for s in PARAMS.skus if s["category"] == "homecare"]
    team = world.teams[tid]
    units = sum(team.inventory.values())
    team.active_skus = codes
    team.inventory = {c: units / len(codes) for c in codes}


def test_engine_runs_keep_one_pool_unless_asked():
    assert bootstrap.new_world(P.load({})).category_pools is False
    assert bootstrap.new_world(PARAMS).category_pools is True


def test_category_shares_follow_the_catalogue_and_add_up():
    cats = category_weights(PARAMS)
    assert sum(share for share, _ in cats.values()) == pytest.approx(1.0)
    assert cats["skincare"][0] > cats["hygiene"][0] > cats["baby"][0]


def test_homecare_is_half_of_personal_care_in_rupees():
    price = {s["code"]: float(s["list_price"]) for s in PARAMS.skus}
    value = {cat: sum(w * price[c] for c, w in units.items())
             for cat, units in mix.market_units(PARAMS).items()}
    personal = sum(value[c] for c in mix.PERSONAL_CARE)
    assert value["homecare"] / personal == pytest.approx(0.5)


def test_everyday_baskets_are_bigger_and_the_market_average_does_not_move():
    basket = mix.category_basket(PARAMS)
    assert basket["homecare"] > 1.4 * basket["skincare"]
    orders = {cat: share for cat, (share, _) in category_weights(PARAMS).items()}
    assert sum(orders[c] * basket[c] for c in basket) == pytest.approx(1.0)


def test_each_point_above_the_market_costs_more_shoppers_than_the_last():
    seg = next(s for s in PARAMS.segments if s["code"] == "urban_convenience")
    keep = [price_keep(g / 100, seg, PARAMS) for g in (0, 10, 20, 30)]
    assert keep[0] == 1.0
    lost = [a - b for a, b in zip(keep, keep[1:])]
    assert lost[0] < lost[1] < lost[2]


def _priced(mult, discount=0.0):
    """Orders of a team priced `mult` x the catalogue, over three months."""
    world = _world()
    tid = list(world.teams)[0]
    team = world.teams[tid]
    team.sku_prices = {c: float(PARAMS.sku(c)["list_price"]) * mult for c in team.active_skus}
    for _ in range(3):
        run_round(world, PARAMS, {tid: {"2.2": discount}})
    return sum(h["orders"] for h in world.teams[tid].history)


def test_fifty_per_cent_above_the_market_collapses_sales():
    base = _priced(1.0)
    assert _priced(1.1) > 0.7 * base
    assert _priced(1.5) < 0.35 * base


def test_the_price_that_counts_is_after_the_discount():
    assert _priced(1.5, discount=1 / 3) > 2 * _priced(1.5)


def test_stock_is_bought_for_the_basket_customers_want():
    world = _world()
    team = list(world.teams.values())[0]
    for _ in range(3):
        run_round(world, PARAMS, {})
        h = team.history[-1]
        assert h["units_sold"] / h["orders"] == pytest.approx(
            mix.units_per_order(team, PARAMS), rel=0.03)


def test_contested_orders_are_conserved_across_pools():
    world = _world()
    ctx = run_round(world, PARAMS, {})
    detail = ctx["share_detail"]
    contested = sum(sum(won.values()) for won in detail["won"].values())
    assert contested == pytest.approx(detail["orders"], rel=1e-9)
    assert sum(detail["category_pools"].values()) == pytest.approx(detail["orders"], rel=1e-9)


def test_a_store_wins_nothing_in_a_category_it_does_not_sell():
    world = _world()
    tid = list(world.teams)[0]
    _homecare_only(world, tid)
    ctx = run_round(world, PARAMS, {})
    won = ctx["category_won"][tid]
    assert won["homecare"] > 0
    assert all(v == 0 for cat, v in won.items() if cat != "homecare")


def test_a_narrow_range_competes_for_fewer_shoppers_only_with_pools():
    base = _world()
    tid = list(base.teams)[0]
    narrow = copy.deepcopy(base)
    _homecare_only(narrow, tid)
    wide_ctx = run_round(copy.deepcopy(base), PARAMS, {})
    narrow_ctx = run_round(narrow, PARAMS, {})
    # New shoppers; repeat customers come back whatever the range.
    def new(ctx):
        return ctx["potential"][tid] - ctx["repeat_demand"][tid]
    assert new(narrow_ctx) < 0.7 * new(wide_ctx)

    off = _world(False)
    off_narrow = copy.deepcopy(off)
    _homecare_only(off_narrow, tid)
    off_ctx = run_round(off_narrow, PARAMS, {})
    assert "category_won" not in off_ctx
    assert off_ctx["potential"][tid] > 0.8 * run_round(copy.deepcopy(off), PARAMS, {})["potential"][tid]


def test_the_basket_follows_the_categories_orders_came_for():
    world = _world()
    ctx = run_round(world, PARAMS, {})
    team = list(world.teams.values())[0]
    shares = mix.category_shares(team, PARAMS, ctx)
    assert sum(shares.values()) == pytest.approx(1.0)
    # Within a category, lines keep their catalogue proportions.
    skin = [c for c in shares if PARAMS.sku(c)["category"] == "skincare"]
    a, b = skin[0], skin[1]
    wa, wb = (float(PARAMS.sku(c)["revenue_weight"]) for c in (a, b))
    assert shares[a] / shares[b] == pytest.approx(wa / wb, rel=1e-9)


def test_new_games_start_with_pools_and_a_running_game_switches_later(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "x", 3, admin_password="admin-pw")
    con = db.connect(path)
    assert db.pools_from(con) == 1 and db.category_pools(con, 1)
    con.execute("UPDATE game SET pools_from = 0"); con.commit()
    db.set_game(con, open_round=1)
    service.process_round(con)
    assert not db.category_pools(con, 2)
    with pytest.raises(ValueError):
        db.set_pools_from(con, 1)            # month 1 has already run
    db.set_pools_from(con, 3)
    assert not db.category_pools(con, 2) and db.category_pools(con, 3)
    from ecomsim.web.app import create_app
    app = create_app(path); app.config["TESTING"] = True
    admin = app.test_client()
    admin.post("/login", data={"username": "admin", "password": "admin-pw"})
    assert "Demand by Category" in admin.get("/admin").get_data(as_text=True) or \
        "Demand by category" in admin.get("/admin").get_data(as_text=True)
