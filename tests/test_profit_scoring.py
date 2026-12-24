"""Rupees earned and profitable orders in the score, and impossible stock orders."""
import copy

import pytest

from ecomsim import bootstrap, params as P, scoring
from ecomsim.engine import run_game
from ecomsim.web import db, service


@pytest.fixture(scope="module")
def game():
    p = P.load({"profit_scoring": 1, "n_teams": 4})
    w = bootstrap.new_world(p, run_id="score")
    run_game(w, p, strategy=lambda w_, r, t: {}, rounds=8)
    return p, w


def test_the_card_still_adds_to_a_hundred():
    card = scoring.scorecard(True)
    assert sum(pts for _, pts, _, _ in card) == 100
    for _, pts, _, ms in card:
        assert not ms or sum(m[2] for m in ms) == pts


def test_breakdown_agrees_with_the_score(game):
    p, w = game
    for t in w.teams.values():
        parts, card = scoring.breakdown(t, p, w.teams), scoring.final_score(t, p, w.teams)
        for pillar in ("p1", "p2", "p3", "p4", "p5"):
            got = sum(v["points"] for k, v in parts.items() if scoring.PILLAR_OF[k] == pillar)
            assert got == pytest.approx(card[pillar])


def test_a_team_that_stops_selling_loses_those_months(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    quit_, active = teams["team_01"], teams["team_02"]
    for h in quit_.history[4:]:
        h["orders"] = 0.0
    card = scoring.final_score(quit_, p, teams)
    assert card["trading"] == 0.5
    assert card["total"] < scoring.final_score(active, p, teams)["total"]


def test_ending_insolvent_caps_the_score(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    teams["team_01"].history[-1]["insolvent"] = True
    assert scoring.final_score(teams["team_01"], p, teams)["total"] <= scoring.INSOLVENT_CAP


def test_more_profitable_orders_score_more(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    for h in teams["team_01"].history:
        h["orders"] *= 3
        h["pnl"]["contribution"] = 9e6
    for h in teams["team_02"].history:
        h["pnl"]["contribution"] = 1e6
    a, b = (scoring.breakdown(teams[t], p, teams) for t in ("team_01", "team_02"))
    assert a["earned"]["points"] == 8 and b["earned"]["points"] == pytest.approx(8 / 9)
    assert a["volume"]["points"] > 2 * b["volume"]["points"]


def test_rupees_typed_as_units_are_refused():
    assert "units, not rupees" in service.validate("7.1", 50_000_000.0)
    assert "units, not rupees" in service.validate("7.1", {"SKU-01": 900_000.0})
    assert service.validate("7.1", {"SKU-01": 3000.0}) is None
    assert service.validate("7.1", 15_000.0) is None


def test_games_under_way_keep_their_score(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "POSITIONING_FOR_NEW_GAMES", True)
    path = tmp_path / "g.db"
    db.init(path, "G", 3, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    assert service.load_params(con)["profit_scoring"] == 1
    con.execute("UPDATE game SET profit_scoring = NULL, round = 3")
    con.commit()
    db.migrate(con)
    con.commit()
    assert service.load_params(con)["profit_scoring"] == 0


def test_profit_after_overheads_is_marked_in_rupees_for_everyone(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    for t, monthly in zip(teams.values(), (400_000, 400_000, -250_000, -1_200_000)):
        for h in t.history:
            h["ebitda"] = monthly
    got = [scoring.breakdown(t, p, teams)["profit"]["points"] for t in teams.values()]
    assert got == pytest.approx([8, 8, 4, 0])          # two teams can both earn it all


def test_repeat_orders_allow_for_the_kind_of_buyer(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    for t, seg, share in (("team_01", "deal_hunters", 0.15), ("team_02", "quality_loyalists", 0.30)):
        for h in teams[t].history:
            h["order_segments"], h["repeat_order_share"] = {seg: h["orders"]}, share
    bargain, loyal = (scoring.breakdown(teams[t], p, teams)["repeat_kind"] for t in ("team_01", "team_02"))
    assert bargain["points"] > loyal["points"]         # half the share, from buyers who rarely return


def test_holding_an_equal_share_is_full_marks_wherever_it_started(game):
    p, w = game
    teams = copy.deepcopy(w.teams)
    for h, s in zip(teams["team_01"].history, [0.5] + [0.25] * 7):
        h["market_share"] = s                          # led early, held its own
    assert scoring.breakdown(teams["team_01"], p, teams)["share_held"]["points"] == 6


def test_a_month_on_its_own_is_marked_on_the_same_card(game):
    p, w = game
    for t in w.teams.values():
        for m in (1, 8):
            card = scoring.month_score(t, p, w.teams, m)
            assert 0 <= card["total"] <= 100 and card["p1"] <= 25 and card["p5"] <= 10


def test_the_old_card_is_untouched():
    keys = [m[0] for _, _, _, ms in scoring.scorecard(False) for m in ms]
    assert "runway" in keys and "share_pp" in keys and "profit" not in keys
