"""A game played again on the category rules, beside the game as it was played."""
import hashlib
import io

import pytest

from ecomsim import founding
from ecomsim.web import db, rerun, service
from ecomsim.web.app import create_app

openpyxl = pytest.importorskip("openpyxl")

RANGES = [["skincare", "haircare", "hygiene"], ["homecare", "hygiene", "haircare"], None, None]


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    """Four teams, five months, on one shared market as the autumn class was."""
    path = tmp_path_factory.mktemp("g") / "g.db"
    db.init(path, "Fall-2026", 4, rounds=5, admin_password="admin-pw")
    con = db.connect(path)
    params = service.load_params(con)
    for i, want in enumerate(RANGES, 1):
        f = founding.Founding.default(params)
        if want:
            f.assortment = [s["code"] for s in params.skus if s["category"] in want][:14]
        db.save_founding(con, f"team_{i:02d}", service.founding_to_dict(f), "x", submitted=True)
    con.execute("UPDATE game SET pools_from = 0, setup_research = 0")
    con.commit()
    for m in range(1, 6):
        for i in range(1, 5):
            if (i, m) != (3, 4):                       # a month one team left blank
                db.submit(con, m, f"team_{i:02d}", {"3.1": 300_000 + 100_000 * i,
                                                    "12.1": ["MR-01"] if m == 2 else []}, "x")
        service.process_round(con)
    return path


def _print(con):
    return hashlib.sha256("\n".join(con.iterdump()).encode()).hexdigest()


def test_the_control_is_the_game_and_the_game_is_not_touched(played):
    con = db.connect(played)
    before = _print(con)
    data = rerun.compare(con)
    assert _print(con) == before
    assert all(gap <= 1e-9 for gap, _ in rerun.control_check(data).values())
    for tid, score in data["played"]["score"].items():
        assert data["control"]["score"][tid]["total"] == pytest.approx(score["total"])
        was = data["played"]["world"].teams[tid]
        assert data["control"]["world"].teams[tid].cash == pytest.approx(was.cash)


def test_the_rerun_sends_no_team_orders_outside_its_range(played):
    con = db.connect(played)
    data = rerun.compare(con)
    category = {s["code"]: s["category"] for s in data["params"].skus}
    for month in data["new"]["months"]:
        assert len(month["market"]) == 5
        for tid in data["labels"]:
            sold = {category[c] for c in month["range"][tid]}
            assert {c for c, v in month["won"][tid].items() if v > 0} <= sold
    assert any(data["new"]["score"][t]["total"] != pytest.approx(data["played"]["score"][t]["total"])
               for t in data["labels"])


def test_the_admin_downloads_it_and_a_team_cannot(played):
    app = create_app(played)
    app.config["TESTING"] = True
    c = app.test_client()
    assert c.get("/admin/rerun.xlsx").status_code == 302
    c.post("/login", data={"username": "admin", "password": "admin-pw"})
    assert "Re-run on the new market rules" in c.get("/admin/games").data.decode()
    got = c.get("/admin/rerun.xlsx")
    assert got.status_code == 200
    book = openpyxl.load_workbook(io.BytesIO(got.data), data_only=True)
    rows = list(book["Standings"].iter_rows(min_row=6, max_row=9, values_only=True))
    assert sorted(r[2] for r in rows) == [1, 2, 3, 4]
    notes = [r[0] for r in book["Read me"].iter_rows(values_only=True) if r[0]]
    assert any(str(n).startswith("Customers also remember") for n in notes)
    con = db.connect(played)
    world = db.load_world(con)
    revenue = sum(h["revenue_net"] for t in world.teams.values() for h in t.history)
    assert sum(r[7] for r in rows) == pytest.approx(revenue)


def test_a_past_game_can_be_rerun_too(played, tmp_path):
    con = db.connect(played)
    kept = db.archive(con, tmp_path / "live.db")
    made = rerun.workbook(db.connect_archive(kept))
    assert made and made[1].endswith(".xlsx")


def test_nothing_to_rerun_before_two_months(tmp_path):
    path = tmp_path / "new.db"
    db.init(path, "New", 2, rounds=12, admin_password="admin-pw")
    assert rerun.workbook(db.connect(path)) is None
