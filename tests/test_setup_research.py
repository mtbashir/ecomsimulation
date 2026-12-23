"""Category sizes are sold in MR-01, and research bought at set-up is real:
charged to opening cash, readable at once, and not returnable."""
import re

import pytest

from ecomsim import bootstrap, founding, params as P
from ecomsim.engine import run_round
from ecomsim.modules import m16_research
from ecomsim.web import db, service
from ecomsim.web.app import create_app

ROW = re.compile(r'<td><strong>(\w+)</strong></td><td class="num">([\d,]+)</td>')


def _read(pools, n=6, run_id="sizes"):
    p = P.load({"n_teams": n})
    w = bootstrap.new_world(p, run_id=run_id, category_pools=pools)
    ctx = run_round(w, p, {})
    return p, ctx, m16_research.read_study(w, p, ctx, "team_01", "MR-01")


def test_mr01_reads_the_orders_the_engine_opened_to_each_category():
    p, ctx, report = _read(True)
    true = ctx["share_detail"]["category_pools"]
    rows = {r["category"]: r for r in report["categories"]}
    assert set(rows) == set(true) and len(rows) == 5
    band = float(p.study("MR-01")["error_band"])
    for cat, row in rows.items():
        assert row["orders"] == pytest.approx(true[cat], rel=2 * band)
    assert sum(r["share"] for r in rows.values()) == pytest.approx(1.0)
    assert sum(r["size"] for r in rows.values()) == pytest.approx(report["market"])
    personal = sum(rows[c]["size"] for c in ("skincare", "haircare", "hygiene"))
    assert rows["homecare"]["size"] / personal == pytest.approx(0.5, rel=0.2)


def test_without_category_markets_the_study_is_what_it_was():
    _, _, report = _read(False)
    assert "categories" not in report and report["seasonal_index"]


# --- set-up ------------------------------------------------------------------------

@pytest.fixture
def game(tmp_path):
    path = tmp_path / "g.db"
    pw = db.init(path, "Jan", 4, rounds=12, admin_password="admin-pw")
    app = create_app(path)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/login", data={"username": "team_01", "password": pw["team_01"]})
    c.post("/brief")
    return c, path


def _form(con, action, research=(), **over):
    """What the set-up page posts for the default business."""
    f = founding.Founding.default(service.load_params(con))
    data = {"action": action, "brand_name": "Sada", "tier": f.tier, "model": f.model,
            "segment_priority": f.segment_priority, "assortment": f.assortment,
            "sourcing": f.sourcing, "tech_stack": f.tech_stack,
            "fulfilment": f.fulfilment, "gateway": f.gateway,
            "cod_enabled": "on" if f.cod_enabled else "",
            "capital_inventory": f.capital_inventory,
            "capital_marketing": f.capital_marketing,
            "capital_technology": f.capital_technology,
            "capital_reserve": f.capital_reserve,
            "research": list(research)}
    return data | over


def _cash(con):
    world = service.first_world(con, service.load_params(con), db.game(con))
    return world.teams["team_01"].cash


def _held(con):
    return db.founding(con, "team_01")["config"]["research"]


def test_a_study_bought_at_setup_is_charged_and_readable_at_once(game):
    c, path = game
    con = db.connect(path)
    assert not ROW.search(c.get("/found").data.decode())
    c.post("/found", data=_form(con, "save"))
    before = _cash(con)
    page = c.post("/found", data=_form(con, "research", ["MR-01"])).data.decode()
    sizes = ROW.findall(page)
    assert len(sizes) == 5
    assert before - _cash(con) == pytest.approx(75_000)
    assert ROW.findall(c.get("/found").data.decode()) == sizes   # same reading every time
    assert ROW.findall(c.get("/research").data.decode()) == sizes


def test_the_reading_is_still_on_the_desk_once_trading(game):
    c, path = game
    con = db.connect(path)
    c.post("/found", data=_form(con, "research", ["MR-01"]))
    sizes = ROW.findall(c.get("/found").data.decode())
    service.process_round(con, "admin")
    assert ROW.findall(c.get("/research").data.decode()) == sizes


def test_a_study_cannot_be_read_and_then_returned(game):
    c, path = game
    con = db.connect(path)
    c.post("/found", data=_form(con, "research", ["MR-01"]))
    for action in ("save", "submit", "research"):
        c.post("/found", data=_form(con, action))
        assert _held(con) == ["MR-01"]


def test_ticking_without_buying_buys_nothing(game):
    c, path = game
    con = db.connect(path)
    page = c.post("/found", data=_form(con, "save", ["MR-01"])).data.decode()
    assert "were not bought" in page and not ROW.search(page)
    assert _held(con) == []


def test_buying_does_not_take_back_a_submitted_setup(game):
    c, path = game
    con = db.connect(path)
    c.post("/found", data=_form(con, "submit"))
    assert db.founding(con, "team_01")["submitted_at"]
    c.post("/found", data=_form(con, "research", ["MR-06"]))
    assert _held(con) == ["MR-06"] and db.founding(con, "team_01")["submitted_at"]


def test_the_setup_page_does_not_give_the_sizes_away(game):
    _, path = game
    con = db.connect(path)
    p = service.load_params(con)
    rows = service.product_catalogue(p, founding.Founding.default(p), True)
    by_cat = {}
    for r in rows:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + r["demand_share"]
    assert len(by_cat) == 5
    assert all(v == pytest.approx(1.0) for v in by_cat.values())


def test_a_game_already_trading_keeps_its_free_unread_studies(tmp_path):
    path = tmp_path / "old.db"
    db.init(path, "Old", 4, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    p = service.load_params(con)
    f = founding.Founding.default(p)
    f.research = ["MR-01"]
    db.save_founding(con, "team_01", service.founding_to_dict(f), "team_01", submitted=True)
    new = _cash(con)
    con.execute("UPDATE game SET setup_research = 0")
    con.commit()
    assert _cash(con) - new == pytest.approx(75_000)
    assert service.load_params(con).study("MR-01")["price"] == 40_000   # what it paid
    assert service.research_desk(con, "team_01")["findings"] == []


# --- New game ----------------------------------------------------------------------

def test_a_new_game_over_an_old_one_starts_on_every_rule(tmp_path):
    """It kept the old game's 'no category markets' in 2.4.0 and 2.5.0."""
    path = tmp_path / "live.db"
    db.init(path, "Fall-2026", 3, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    con.execute("UPDATE game SET round = 12, pools_from = 0, setup_research = 0")
    con.commit()
    db.new_game(con, path, "January", 4, 12, "founding", False)
    assert db.category_pools(con, 1) and db.setup_research(con)


def test_a_game_created_with_that_fault_is_put_right_unless_it_has_started(tmp_path):
    path = tmp_path / "live.db"
    db.init(path, "January", 3, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    for rnd, on in ((0, True), (2, False)):
        con.execute("UPDATE game SET round = ?, pools_from = 0, "
                    "created_at = '2026-12-23T08:00:00+00:00'", (rnd,))
        con.commit()
        create_app(path)
        assert db.category_pools(db.connect(path), rnd + 1) is on
