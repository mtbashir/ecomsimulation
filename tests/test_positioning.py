"""The consumer-goods market rules: price judged against earned standing."""
import pytest

from ecomsim import bootstrap, params as P, positioning
from ecomsim.engine import run_round
from ecomsim.web import db


@pytest.fixture(autouse=True)
def _new_games_on(monkeypatch):
    monkeypatch.setattr(db, "POSITIONING_FOR_NEW_GAMES", True)


EARN = {"1.5": "premium", "10.5": "full", "3.8": 400_000, "3.9": 550_000, "7.4": 250_000}


def _seg(p, code):
    return next(s for s in p.segments if s["code"] == code)


def _play(price=1.0, decisions=None, months=6, rules=1, others=None):
    p = P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 6})
    w = bootstrap.new_world(p, run_id="pos")
    me = w.teams["team_01"]
    me.sku_prices = {c: float(p.sku(c)["list_price"]) * price for c in me.active_skus}
    out = []
    for _ in range(months):
        d = {t: dict(others or {}) for t in w.teams}
        d["team_01"] = dict(decisions or {})
        ctx = run_round(w, p, d)
        out.append((me.market_standing, sum(ctx["share_detail"]["won"]["team_01"].values()), ctx))
    return p, w, out


def test_accepted_price_slides_from_unproven_to_earned():
    p = P.load()
    top = _seg(p, "premium_gifting")
    assert positioning.acceptable(0, top) == 1.0
    assert positioning.acceptable(1, top) == pytest.approx(1.6)
    assert positioning.keep(1.6, 1.0, top, p) == 1.0
    assert positioning.keep(1.5, 0.15, top, p) < positioning.keep(1.5, 0.85, top, p)
    first, second = (positioning.keep(x, 0, top, p) for x in (1.2, 1.4))
    assert 1 - first < first - second                      # losses accelerate


def test_the_weakest_pillar_holds_standing_back():
    full = dict.fromkeys(positioning.PILLARS, 1.0)
    assert positioning.earned(full) == 1.0
    assert positioning.earned(full | {"creatives": 0.0}) == pytest.approx(0.4)


def test_a_premium_is_earned_in_about_four_months_and_fades():
    _, w, got = _play(1.5, EARN, months=4)
    assert got[3][0] > 0.75 and got[0][0] < 0.55
    _, _, idle = _play(1.5, {"3.8": 0, "3.9": 0, "7.4": 0}, months=6)
    assert idle[-1][0] < 0.35


def test_an_earned_premium_wins_far_more_than_a_claimed_one():
    earned = _play(1.5, EARN)[2][-1][1]
    claimed = _play(1.5, {"1.5": "premium", "3.8": 0, "3.9": 0, "7.4": 0})[2][-1][1]
    assert earned > 2.5 * claimed


def test_all_orders_in_a_category_are_shared_out():
    ctx = _play()[2][-1][2]
    detail = ctx["share_detail"]
    for cat, orders in detail["category_pools"].items():
        assert sum(x.get(cat, 0.0) for x in detail["category_won"].values()) == pytest.approx(orders)


def test_unserved_shoppers_are_never_created():
    ctx = _play(others={"7.5": 0.0})[2][-1][2]
    served = sum(ctx["orders_reoffered"].values())
    assert served <= sum(ctx["potential"][t] for t in ctx["orders_own"]) + 1e-6


def test_off_means_the_old_price_rules():
    a, b = _play(1.2, rules=0), _play(1.2, rules=0)
    assert a[2][-1][1] == b[2][-1][1] and a[1].teams["team_01"].market_standing is None


def test_new_games_have_it_and_games_under_way_do_not(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "G", 3, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    assert db.positioning_rules(con)
    con.execute("UPDATE game SET positioning_rules = NULL, round = 4")
    con.commit()
    db.migrate(con)
    con.commit()
    assert not db.positioning_rules(con)
    db.new_game(con, path, "Next", 3, 12, "founding", False)
    assert db.positioning_rules(con)


def test_marking_up_an_unshared_niche_still_costs_orders(tmp_path):
    """No other team sells homecare, but the AI rivals do, at market prices."""
    from ecomsim.web import service
    orders = []
    for i, price in enumerate((1.0, 1.5)):
        path = tmp_path / f"n{i}.db"
        db.init(path, "N", 3, rounds=12, admin_password="admin-pw")
        con = db.connect(path)
        p = service.load_params(con)
        from ecomsim import founding
        f = founding.Founding.default(p)
        f.assortment = [s["code"] for s in p.skus if s["category"] in ("homecare", "hygiene", "baby")] + ["SKU-01"]
        f.prices = {c: round(float(p.sku(c)["list_price"]) * price) for c in f.assortment}
        db.save_founding(con, "team_01", service.founding_to_dict(f), "x", submitted=True)
        for _ in range(4):
            service.process_round(con)
        orders.append(sum(h["orders"] for h in db.load_world(con).teams["team_01"].history))
    assert orders[1] < 0.5 * orders[0]
