"""The strategy grid: who chose what, at a glance.

Options run down the page, teams across it, "Yes" where a team picked the
option. The instructor should be able to read the shape of the field - who
went premium, who is alone on the marketplace - without opening a report.
"""
from __future__ import annotations

import re

import pytest

from ecomsim import founding as F
from ecomsim.web import compare, db, service
from ecomsim.web.app import create_app


@pytest.fixture
def game(tmp_path):
    path = tmp_path / "g.db"
    db.init(path, "Test", 3, rounds=12, admin_password="admin-pw")
    app = create_app(path)
    app.config["TESTING"] = True
    con = db.connect(path)
    params = service.load_params(con)
    for tid, tier, model, statement in [
            ("team_01", "premium", "d2c", "Clean beauty for the city"),
            ("team_02", "value", "marketplace_first", "Everyday prices, every day"),
    ]:
        f = F.Founding.default(params)
        f.brand_name, f.tier, f.model = f"Brand {tid[-1]}", tier, model
        f.positioning_statement = statement
        db.save_founding(con, tid, service.founding_to_dict(f), tid,
                         submitted=True)
    con.close()
    admin = app.test_client()
    admin.post("/login", data={"username": "admin", "password": "admin-pw"})
    return app, path, admin


def _row(page: str, label: str) -> list[str]:
    """The cells of the grid row whose option label is `label`."""
    m = re.search(r'<tr class="[^"]*">\s*<td class="opt">' + re.escape(label)
                  + r'</td>(.*?)</tr>', page, re.S)
    assert m, f"no row {label!r}"
    cells = re.findall(r'<td class="(yes|c|v|n)"[^>]*>(.*?)</td>', m.group(1), re.S)
    return ["Yes" if k == "yes" else re.sub(r"<[^>]+>", "", v).strip()
            for k, v in cells]


def _months(page: str) -> str:
    """Only the month section: founding has a gateway row with the same labels."""
    return page.split("<h2>Month Decisions</h2>", 1)[1]


def test_each_option_is_a_row_and_each_team_a_column(game):
    _app, _path, admin = game
    page = admin.get("/admin/strategy").get_data(as_text=True)
    assert "Brand 1" in page and "Brand 2" in page
    # Premium, value, mainstream - one row each, Yes under whoever chose it.
    assert _row(page, "Premium") == ["Yes", "–", "–", "1"]
    assert _row(page, "Value") == ["–", "Yes", "–", "1"]
    assert _row(page, "Mainstream")[:3] == ["–", "–", "–"]


def test_every_positioning_statement_gets_its_own_row(game):
    _app, _path, admin = game
    page = admin.get("/admin/strategy").get_data(as_text=True)
    assert _row(page, "Clean beauty for the city")[:3] == ["Yes", "–", "–"]
    assert _row(page, "Everyday prices, every day")[:3] == ["–", "Yes", "–"]


def test_a_team_that_has_not_chosen_is_shown_as_not_set(game):
    _app, _path, admin = game
    page = admin.get("/admin/strategy").get_data(as_text=True)
    assert "Not set" in page


def test_month_decisions_show_what_is_in_force(game):
    _app, path, admin = game
    con = db.connect(path)
    db.submit(con, 1, "team_01", {"9.3": "C", "3.1": 250000}, "team_01")
    db.submit(con, 1, "team_02", {"9.3": "B"}, "team_02")
    # Month 2: team_02 changes its gateway, team_01 does not resubmit.
    db.submit(con, 2, "team_02", {"9.3": "A"}, "team_02")
    db.set_game(con, round=1, open_round=2)
    con.close()

    page = _months(admin.get("/admin/strategy?month=2").get_data(as_text=True))
    assert _row(page, "Gateway C - most reliable")[:3] == ["Yes", "–", "–"]
    assert _row(page, "Gateway A - balanced")[:3] == ["–", "Yes", "–"]

    month1 = _months(admin.get("/admin/strategy?month=1").get_data(as_text=True))
    assert _row(month1, "Gateway B - least reliable")[:3] == ["–", "Yes", "–"]
    assert "PKR 250,000" in month1


def test_in_force_takes_the_latest_submission_up_to_the_month(game):
    _app, path, _admin = game
    con = db.connect(path)
    db.submit(con, 1, "team_01", {"2.2": 0.05}, "team_01")
    db.submit(con, 3, "team_01", {"2.2": 0.10}, "team_01")
    held = compare.in_force(con, ["team_01"], 2)
    assert held["team_01"]["2.2"] == 0.05
    assert compare.in_force(con, ["team_01"], 3)["team_01"]["2.2"] == 0.10
    con.close()


def test_a_nonsense_month_does_not_break_the_page(game):
    _app, _path, admin = game
    for m in ("x", "-4", "999"):
        assert admin.get(f"/admin/strategy?month={m}").status_code == 200


def test_the_grid_is_for_the_instructor_only(game):
    app, _path, _admin = game
    pw = db.connect(_path)
    db.set_password(pw, "team_01", "secret-1")
    pw.close()
    team = app.test_client()
    team.post("/login", data={"username": "team_01", "password": "secret-1"})
    assert team.get("/admin/strategy").status_code == 403


def _run(path, rounds=1):
    con = db.connect(path)
    for _ in range(rounds):
        service.process_round(con)
    con.close()


def test_founding_is_folded_away_and_every_group_starts_closed(game):
    _app, _path, admin = game
    page = admin.get("/admin/strategy").get_data(as_text=True)
    assert '<details class="sx" id="founding" data-key="founding">' in page
    assert re.search(r'<details class="g" data-key="[^"]+" open', page) is None


def test_headings_are_in_title_case_but_brands_are_not(game):
    app, path, admin = game
    con = db.connect(path)
    db.set_identity(con, "team_03", {"brand_name": "the innovators"})
    con.close()
    page = admin.get("/admin/strategy").get_data(as_text=True)
    assert "<h2>Founding Choices (Round 0)</h2>" in page
    assert "Who You Sell To" in page and "Who Chose What" in page
    assert '<th class="nc">Team 3<small>the innovators</small>' in page


@pytest.mark.parametrize("how", ["brand", "account"])
def test_a_team_named_as_ai_goes_last(game, how):
    _app, path, admin = game
    con = db.connect(path)
    if how == "brand":
        db.set_identity(con, "team_01", {"brand_name": "AI Rivals"})
    else:
        db.rename_team(con, "team_01", "AI Team")
    con.close()
    page = admin.get("/admin/strategy").get_data(as_text=True)
    heads = re.findall(r'<th class="nc">([^<]+)', page)
    assert heads[-1] == "Team 1" and len(heads) == 3


def test_the_range_table_shows_each_price_and_discount(game):
    _app, path, admin = game
    con = db.connect(path)
    params = service.load_params(con)
    sku = F.Founding.default(params).assortment[0]
    name = params.sku(sku)["name"]
    db.submit(con, 1, "team_01", {"1.1": {sku: {"price": 999, "discount": 0.15}}},
              "team_01")
    db.submit(con, 1, "team_02", {"2.2": 0.05}, "team_02")
    db.set_game(con, open_round=1)
    con.close()
    page = _months(admin.get("/admin/strategy?month=1").get_data(as_text=True))
    section = page.split("Range and Prices", 1)[1].split("</table>", 1)[0]
    row = re.search(r"<td class=\"opt\">" + re.escape(name) + r"</td>(.*?)</tr>",
                    section, re.S).group(1)
    assert "999" in row and "15% off" in row
    assert "5% off" in row          # team_02's site-wide discount applies


def test_the_stock_table_reports_stock_cover_and_orders(game):
    _app, path, admin = game
    _run(path)
    page = _months(admin.get("/admin/strategy?month=1").get_data(as_text=True))
    section = page.split("Stock by Product", 1)[1].split("</table>", 1)[0]
    assert "All products" in section
    # Three labelled rows per product; the team columns hold only numbers.
    assert section.count('<span class="met">Stock</span>') > 3
    assert '<span class="met">Cover, weeks</span>' in section
    assert '<span class="met">Order</span>' in section
    assert " wk</td>" not in section


def test_a_board_memo_is_shown_in_full(game):
    _app, path, admin = game
    memo = "We are pulling back on TikTok and doubling down on repeat buyers " \
           "because our cohort data says the second order is where we make money."
    con = db.connect(path)
    db.submit(con, 1, "team_01", {"12.5": memo}, "team_01")
    db.set_game(con, open_round=1)
    con.close()
    page = admin.get("/admin/strategy?month=1").get_data(as_text=True)
    assert memo in page


def test_changes_on_last_month_are_marked():
    from ecomsim.web import compare
    before = [{"label": "Soap", "cells": [{"price": "500", "discount": "10% off"}, None]}]
    now = [{"label": "Soap", "cells": [{"price": "550", "discount": ""}, None]}]
    compare.with_change(now, before, ("price", "discount"), points=("discount",))
    chg = now[0]["cells"][0]["chg"]
    assert chg["price"] == ("up", "10%") and chg["discount"] == ("down", "10 pts")
    same = [{"label": "Soap", "cells": [{"price": "500", "discount": "10% off"}]}]
    compare.with_change(same, before, ("price", "discount"), points=("discount",))
    assert same[0]["cells"][0]["chg"] == {}, "nothing marked where nothing moved"
