"""What students read matches the engine, and follows the game's own rules."""
import html
import re

import pytest

from ecomsim import bootstrap, params as P
from ecomsim.engine import run_round
from ecomsim.modules import m02_events
from ecomsim.web import db, service
from ecomsim.web.app import create_app


def _pages(tmp_path, old: bool):
    """{page: its text}, as team_01 and the instructor read them."""
    path = str(tmp_path / f"{'old' if old else 'new'}.db")
    passwords = db.init(path, "G", 2, rounds=12, admin_password="admin-pw")
    if old:
        con = db.connect(path)
        con.execute("UPDATE game SET engine_repairs = 0, positioning_rules = 0, "
                    "profit_scoring = 0")
        con.commit()
        con.close()
    app, out = create_app(path), {}
    for user, word, urls in (
            ("team_01", passwords["team_01"],
             ["/", "/found", "/brief", "/handbook", "/guide/scoring", "/guide/marketing", "/research"]),
            ("admin", "admin-pw", ["/admin/playbook"])):
        c = app.test_client()
        c.post("/login", data={"username": user, "password": word})
        for url in urls:
            page = c.get(url, follow_redirects=True)
            assert page.status_code == 200, url
            out[url] = _words(page.get_data(as_text=True))
    return out


def _words(page: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())


def test_a_new_game_reads_its_own_rules(tmp_path):
    new = _pages(tmp_path, old=False)
    assert "About 50 points treat the year as a whole" in new["/guide/scoring"]
    assert "worth 25 points, compare you with the best team" in new["/brief"]
    assert "It is also one of the five things" in new["/handbook"]
    assert "Only customer service changes your results" in new["/found"]
    assert "four months to earn" in new["/found"]
    assert "lost or damaged on the way" in new["/admin/playbook"]


def test_an_older_game_is_not_told_the_new_rules(tmp_path):
    old = _pages(tmp_path, old=True)
    assert "later months count more" in old["/guide/scoring"]
    assert "About 50 points" not in old["/guide/scoring"] + old["/brief"]
    assert "brand's standing" not in old["/handbook"]
    assert "You set the customer service team each month" in old["/found"]
    assert "four months to earn" not in old["/found"]
    assert "lost or damaged on the way" not in old["/admin/playbook"]


def test_a_study_read_follows_what_it_measured():
    p = P.load()
    was = service._finding("MR-16", {"status": "ok", "reported": 0.1, "error_band": 0.03}, p, None)
    now = service._finding("MR-16", {"status": "ok", "reported": 0.1, "error_band": 0.03,
                                     "parts": {"expectation": 0.02, "quality": 0.03,
                                               "ordinary": 0.05}}, p, None)
    assert was["asks"] == service.STUDY_READS["MR-16"]["asks"]
    assert (now["asks"], now["read"]) == service.NEW_STUDY_READS["MR-16"]


def test_every_event_has_a_plain_name():
    codes = ({e[0] for e in m02_events.SCHEDULED.values()}
             | {e[0] for e in m02_events.STOCHASTIC})
    assert codes == set(m02_events.NAMES)
    warning = service._finding("MR-05", {"status": "ok", "warning": {"round": 6, "event": "EV-04"}},
                               P.load(), None)
    assert warning["headline"] == "Dearer online ads expected in month 6"


def test_what_the_help_says_about_returns_and_cash_on_delivery_is_so():
    """10.4 moves returns and not conversion; no cash on delivery means no refusals and
    somewhat fewer buyers; packaging moves the rating and not returns."""
    p = P.load({"n_teams": 4, "events_enabled": 0, "category_pools": 1,
                "positioning_rules": 1, "engine_repairs": 1})

    def month4(**decisions):
        w = bootstrap.new_world(p, run_id="help")
        for _ in range(4):
            run_round(w, p, {"team_01": decisions})
        return w.teams["team_01"].history[-1]

    base, free = month4(), month4(**{"10.4": "free"})
    assert free["return_rate"] > 1.3 * base["return_rate"]
    assert free["conversion_rate"] == base["conversion_rate"]
    prepaid = month4(**{"9.1": "off"})
    assert prepaid["pnl"]["rto_cost"] < base["pnl"]["rto_cost"]
    assert 0.80 < prepaid["conversion_rate"] / base["conversion_rate"] < 0.95
    boxed = month4(**{"8.5": "premium"})
    assert boxed["rating"] > base["rating"]
    assert boxed["return_rate"] == pytest.approx(base["return_rate"], rel=1e-3)   # its buyers differ a little
