"""Price memory: a price above the fair one loses customers over the months (docs/03, mechanism 14)."""
import io
import math
import pickle
import re

import pytest

from ecomsim import (allocation, bootstrap, debrief, mix, params as P, positioning, report,
                     workbook)
from ecomsim.engine import run_game, run_round
from ecomsim.modules import m07_share, m16_research
from ecomsim.web import db, service
from strategies.archetypes import ARCHETYPES

SERUM, SOAP = "SKU-03", "SKU-11"
WELL_RUN = {"3.1": 330_000, "3.2": 160_000, "3.4": 120_000, "3.8": 300_000, "3.9": 300_000,
            "6.1": 120_000, "7.4": 250_000, "8.5": "branded"}


def _params(rules=1, **over):
    return P.load({"category_pools": 1, "positioning_rules": rules, "n_teams": 4, **over})


def _price(p, team, level, **lines):
    codes = mix.active(team, p)
    team.sku_prices = {c: float(p.sku(c)["list_price"]) * lines.get(c, level) for c in codes}


def _play(months=3, price=1.2, decisions=None, others=1.0, p=None, lines=None, opened=(),
          **over):
    """team_01 at `price`, the rest at `others`; the last month's ctx."""
    p = p or _params(**over)
    w = bootstrap.new_world(p, run_id="memory")
    for tid, team in w.teams.items():
        _price(p, team, price if tid == "team_01" else others,
               **({c.replace("_", "-"): x for c, x in (lines or {}).items()}
                  if tid == "team_01" else {}))
    ctx = None
    for _ in range(months):
        ctx = run_round(w, p, {"team_01": dict(decisions or {})}, decision_overrides={
            c: {"enabled": True, "unlock_round": 1} for c in opened})
    return p, w, ctx


def _view(ctx, tid="team_01"):
    return ctx["price_view"][tid]


# --- The instructor's estimate ------------------------------------------------------

def test_ten_percent_above_similar_stores_loses_few_orders_first_and_half_in_a_year():
    """The calibration. Eight alike, well-run stores at +10%; one goes 10% above the rest.
    His estimate: about 5% of orders at the start, 20-30% over the year, 40-50% in the end."""
    p = P.load({"category_pools": 1, "positioning_rules": 1, "n_teams": 8})

    def orders(extra, seed):
        w = bootstrap.new_world(p, run_id=f"cal{seed}")
        w.full_costs = True
        me = list(w.teams)[seed % 8]
        for tid, team in w.teams.items():
            _price(p, team, 1.1 * (1 + extra if tid == me else 1))
        run_game(w, p, strategy=lambda w_, r, t: ARCHETYPES["balanced"](w_, r, t, 0.5) | WELL_RUN,
                 rounds=12)
        return [h["orders"] for h in w.teams[me].history]
    usual, dear = ([sum(m) for m in zip(*(orders(x, s) for s in range(8)))] for x in (0, 0.10))
    lost = [1 - d / u for d, u in zip(dear, usual)]
    assert 0.02 <= lost[0] <= 0.07
    assert sum(lost[:3]) / 3 <= 0.10
    assert 0.15 <= lost[5] <= 0.28
    assert 0.40 <= sum(lost[10:]) / 2 <= 0.50
    assert 0.20 <= 1 - sum(dear) / sum(usual) <= 0.30
    three = [sum(lost[i:i + 3]) / 3 for i in range(10)]
    assert all(b >= a - 0.02 for a, b in zip(three, three[1:]))


# --- The fair price -----------------------------------------------------------------

def test_standing_and_tier_raise_the_fair_price():
    p = P.load()
    fair = lambda s, t: positioning.fair_price(s, t, [], p)[0]
    assert fair(0.2, "standard") == 1.0 and fair(0.9, "standard") == pytest.approx(1.10)
    assert fair(0.9, "premium") == pytest.approx(1.40)
    assert 1 < fair(0.5, "premium") < fair(0.9, "premium")
    assert fair(0.9, "economy") == fair(0.1, "economy") == pytest.approx(0.95)


def test_similar_stores_carry_at_most_half_the_weight():
    p = P.load()
    alone, none = positioning.fair_price(0.6, "standard", [], p)
    assert none is None
    fair, similar = positioning.fair_price(0.6, "standard", [(1.3, 0.6, "standard")] * 7, p)
    assert similar == pytest.approx(1.3)
    assert fair == pytest.approx((alone + 1.3) / 2)
    far, _ = positioning.fair_price(0.6, "standard", [(1.3, 0.05, "premium")], p)
    assert far == pytest.approx(alone, abs=0.001)


def test_quality_left_on_automatic_uses_the_tier_it_sources():
    assert [positioning._tier(x) for x in (0.38, 0.47, 0.60, 0.62, 0.80, 0.88)] == [
        "economy", "economy", "standard", "standard", "premium", "premium"]
    for quality, tier, top in (("premium", "premium", 0.9), ("economy", "economy", 0.05),
                               ("", "standard", 0.3)):
        as_is, raised = (_view(_play(1, decisions={"1.5": quality}, **over)[2])["fair"]
                         for over in ({}, {f"price_worth_{tier}": top}))
        assert raised > as_is + 0.01, tier


def test_a_cheap_category_does_not_hide_a_dear_one():
    """Serum up, everything else cheap: the average looks fair, skincare does not."""
    _, _, ctx = _play(1, 0.80, lines={SERUM.replace("-", "_"): 2.0})
    v = _view(ctx)
    assert v["price"] < 1.10
    assert v["over"]["skincare"] > 0.1 and v["over"]["hygiene"] == 0
    assert v["gap"] > 0 and v["kept"] < 1


# --- Memory -------------------------------------------------------------------------

def test_at_or_under_the_fair_price_nothing_is_lost():
    with_, without = (_play(4, 0.85, others=0.85, price_memory_strength=k)[1] for k in (6, 0))
    for tid, team in with_.teams.items():
        got = [dict(h) for h in team.history]
        for h in got:
            view = h.pop("price_view")
            assert view["kept"] == 1 and view["orders_lost"] == 0 and not view["above"]
        assert got == without.teams[tid].history


def test_the_loss_builds_then_stays_then_fades():
    p = _params(price_memory_months=3)
    w = bootstrap.new_world(p, run_id="fade")
    team, kept = w.teams["team_01"], []
    for month in range(1, 8):
        _price(p, team, 1.15 if month <= 3 else 0.85)
        kept.append(_view(run_round(w, p, {}))["kept"])
    assert 1 > kept[0] > kept[1] > kept[2]
    assert kept[2] < kept[3] < kept[4] < kept[5] == 1     # out of memory three months later
    assert len(team.price_gaps) == 3


def test_a_large_jump_is_noticed_at_once():
    p, _, ctx = _play(1, 1.6)
    v = _view(ctx)
    assert v["slow"] == p["price_slow_part"] < v["gap"]
    assert v["kept"] < 0.35
    assert _view(_play(1, 1.1)[2])["kept"] > 0.9


def test_discounts_count_and_delivery_fees_do_not():
    full, cut, fee = (_view(_play(1, 1.2, d)[2]) for d in (
        {"2.4": 0}, {"2.4": 0, "2.2": 0.10}, {"2.4": 9000}))
    assert cut["price"] == pytest.approx(0.9 * full["price"]) and cut["kept"] > full["kept"]
    assert fee["price"] == full["price"] and fee["kept"] == full["kept"]


def test_memory_survives_a_save_and_old_worlds_load():
    p = _params()

    def run(save):
        w = bootstrap.new_world(p, run_id="save")
        _price(p, w.teams["team_01"], 1.2)
        for m in range(6):
            if save and m == 3:
                w = pickle.loads(pickle.dumps(w))
            run_round(w, p, {})
        return w.teams["team_01"]
    assert run(True).history == run(False).history
    w = bootstrap.new_world(p, run_id="old")
    for team in w.teams.values():
        del team.__dict__["price_gaps"]
    run_round(pickle.loads(pickle.dumps(w)), p, {})


# --- Each response carries it once --------------------------------------------------

def _felt(monkeypatch, seen, kept, price=1.2):
    """Month 1 with team_01's price memory set by hand."""
    real = positioning.felt
    draws, inner = [], m07_share._draws

    def spy(*a):
        out = inner(*a)
        if out["team_01"] > 0:            # a category it sells
            draws.append(out["team_01"])
        return out
    with monkeypatch.context() as m:
        m.setattr(positioning, "felt",
                  lambda ctx, t: (seen, kept) if t == "team_01" else real(ctx, t))
        m.setattr(m07_share, "_draws", spy)
        p, _, ctx = _play(1, price, {"4.1": "on"}, opened=["4.1"])
    return p, ctx, draws


def test_demand_repeat_orders_conversion_and_marketplace_each_carry_the_share_kept_once(
        monkeypatch):
    (_, a, da), (_, b, db_) = (_felt(monkeypatch, 1.0, k) for k in (1.0, 0.5))
    assert len(da) > 10 and [y / x for x, y in zip(da, db_)] == pytest.approx([0.5] * len(da))
    one = lambda ctx, key: ctx[key]["team_01"]
    for key in ("price_keep", "repeat_demand", "conversion_rate", "mp_demand"):
        assert one(a, key) > 0
        assert one(b, key) / one(a, key) == pytest.approx(0.5), key
    for ctx in (a, b):
        cr = one(ctx, "cr_parts")
        assert math.prod(cr[k] for k, _ in allocation.CR_PARTS) == pytest.approx(
            one(ctx, "conversion_rate"))


def test_the_slow_part_is_hidden_from_every_other_price_term_but_not_the_low_price_lift(
        monkeypatch):
    (p, a, da), (_, b, db_) = (_felt(monkeypatch, s, 1.0) for s in (1.0, 0.9))
    assert all(y > x for x, y in zip(da, db_))
    assert b["price_keep"]["team_01"] > a["price_keep"]["team_01"]
    for price in (0.85, 1.3):
        p, ctx, _ = _felt(monkeypatch, 0.9, 1.0, price=price)
        near = ctx["price_vs_market"]["team_01"]
        pull = positioning.offer_pull({c: x * 0.9 for c, x in near.items()},
                                      ctx["standing"]["team_01"], p) ** p["offer_conversion"]
        real = sum(near.values()) / len(near)
        assert (real < 1) is (price < 1)
        assert ctx["cr_parts"]["team_01"]["price"] == pytest.approx(
            max(0.3, min(p["offer_conversion_cap"], pull))
            * min(1.0, real) ** -p["low_price_lift"])


def test_repeat_customers_judge_the_price_without_its_slow_part():
    p, w, ctx = _play(1, 1.3)
    team = w.teams["team_01"]

    def kept(price, **view):
        ctx = {"price_vs_market": {"team_01": {"skincare": price}}}
        return m07_share._customers_kept(team, {}, {}, p, ctx | (
            {"price_view": {"team_01": view}} if view else {}))
    assert kept(1.5, slow=0.1, kept=0.8) == pytest.approx(0.8 * kept(1.5 * math.exp(-0.1)))
    assert kept(1.5 * math.exp(-0.1)) > kept(1.5)


def test_the_engine_passes_on_what_it_judged():
    _, _, ctx = _play(2, 1.3)
    v = _view(ctx)
    assert positioning.felt(ctx, "team_01") == (math.exp(-v["slow"]), v["kept"])
    assert ctx["cr_parts"]["team_01"]["price_memory"] == v["kept"] < 1
    assert positioning.felt({}, "team_01") == (1.0, 1.0)


# --- Games without it ---------------------------------------------------------------

@pytest.mark.parametrize("over", [{"price_memory_strength": 0}, {"rules": 0}])
def test_games_without_it_do_not_change(over):
    """Every other price-memory parameter moved: nothing reads them."""
    _, a, ctx = _play(4, 1.4, **over)
    _, b, _ = _play(4, 1.4, **over, price_shock=20, price_slow_part=0, price_worth_standard=0.4,
                    price_memory_months=3)
    assert "price_view" not in ctx
    for tid, team in a.teams.items():
        assert team.history == b.teams[tid].history
        assert team.price_gaps == [] and "price_view" not in team.history[-1]


# --- What students read -------------------------------------------------------------

def test_the_record_keeps_what_rivals_charge_for_mr02():
    p, w, ctx = _play(3, 1.3)
    got = w.teams["team_01"].history[-1]["price_view"]
    assert set(got) == {"price", "fair", "gap", "kept", "above", "orders_lost"}
    assert got["orders_lost"] > 0
    similar = _view(ctx)["similar"]
    for study in (m16_research.read_study(w, p, ctx, "team_01", "MR-02"),
                  m16_research.read_study(w, p, ctx, "team_01", "MR-19")["bundles"]["MR-02"]):
        assert study["similar"] == pytest.approx(similar, rel=0.08)
        text = service._finding("MR-02", study, p, None)["verdict"]
        assert f"about {study['similar']:.0%} of catalogue prices" in text
    p, w, ctx = _play(1, price_memory_strength=0)
    study = m16_research.read_study(w, p, ctx, "team_01", "MR-02")
    assert "similar" not in study and "verdict" not in service._finding("MR-02", study, p, None)


def test_orders_lost_stop_at_the_stock_on_hand():
    _, w, ctx = _play(4, 1.3, {"7.1": 0})
    h = w.teams["team_01"].history[-1]
    assert h["price_view"]["orders_lost"] <= max(
        0.0, ctx["stock_capacity"]["team_01"] - h["orders"]) + 1e-6


def test_the_report_and_the_debrief_say_it(tmp_path):
    p, w, _ = _play(2, 1.3)
    team = w.teams["team_01"]
    view = team.history[-1]["price_view"]
    html = report.render(team, 2, tmp_path).read_text()
    assert "Is Your Price Fair?" in html and "customers remember for a year" in html
    assert f"<td>{round(view['fair'], 2):.0%}</td>" in html
    assert f"<td>{view['orders_lost']:,.0f}</td>" in html

    def warned(w, p):
        room = {t: x.history[-1] for t, x in w.teams.items()}
        _, watch = debrief._observations(w.teams["team_01"], p, {}, room["team_01"], room, [])
        return any("two months running" in x for x in watch)
    assert warned(w, p)
    first = _play(1, 1.3)
    assert not warned(first[1], first[0])
    p, w, _ = _play(2, 1.3, price_memory_strength=0)
    assert not warned(w, p)
    assert "Is Your Price Fair?" not in report.render(w.teams["team_01"], 2, tmp_path).read_text()


def test_the_workbook_shows_it_and_the_gap_is_a_formula():
    openpyxl = pytest.importorskip("openpyxl")
    p, w, _ = _play(3, 1.3)
    team = w.teams["team_01"]
    data = workbook.build(team, p, "Test", 3)

    def rows(values):
        ws = openpyxl.load_workbook(io.BytesIO(data), data_only=values)["KPIs"]
        return {r[0].value: [c.value for c in r[1:]] for r in ws.iter_rows() if r[0].value}
    v, x = rows(True), rows(False)
    for i, h in enumerate(team.history):
        view, fair = h["price_view"], v["Fair price for a store like yours"][i]
        assert fair == pytest.approx(round(view["fair"], 2))
        assert v["Your price against the catalogue"][i] == pytest.approx(view["price"])
        assert v["Your price against the fair one"][i] == pytest.approx(view["price"] / fair - 1)
        assert v["Orders lost to price, about"][i] == pytest.approx(view["orders_lost"])
        assert str(x["Your price against the fair one"][i]).startswith("=")
    p, w, _ = _play(1, price_memory_strength=0)
    wb = openpyxl.load_workbook(io.BytesIO(workbook.build(w.teams["team_01"], p, "T", 1)))
    assert "Fair price for a store like yours" not in [r[0].value for r in wb["KPIs"].iter_rows()]


def test_the_allocation_workbook_shows_the_factor_only_where_it_bites():
    openpyxl = pytest.importorskip("openpyxl")

    def heads(**over):
        p, w, ctx = _play(1, 1.3, **over)
        data = allocation.build([allocation.capture(w, p, ctx)], {t: t for t in w.teams},
                                lambda c, v: str(v))
        ws = openpyxl.load_workbook(io.BytesIO(data))["Conversion"]
        names = [c.value for c in ws[1]]
        row = [c.value for c in ws[2]]
        a, b = names.index("Base rate"), names.index("Conversion rate")
        assert math.prod(row[a:b]) == pytest.approx(row[b])
        return names
    assert "Price memory (customers kept)" in heads()
    assert "Price memory (customers kept)" not in heads(price_memory_strength=0)


def test_the_dossier_shows_what_similar_stores_charge(tmp_path):
    from ecomsim.web.app import create_app
    p, w, ctx = _play(1, 1.3)
    study = m16_research.read_study(w, p, ctx, "team_01", "MR-19")
    path = tmp_path / "g.db"
    db.init(path, "D", 2, rounds=12, admin_password="admin-pw")
    app = create_app(path)
    with app.test_request_context():
        macro = app.jinja_env.get_template("_finding.html").module.finding
        html = str(macro(service._finding("MR-19", study, p, None), links=False))
    assert "Stores like yours charge about" in html


@pytest.mark.parametrize("on", [True, False])
def test_the_site_explains_it_only_in_games_with_the_rule(tmp_path, on):
    from ecomsim.web.app import create_app
    path = tmp_path / "g.db"
    pw = db.init(path, "Memory", 2, rounds=12, admin_password="admin-pw")
    con = db.connect(path)
    if not on:
        con.execute("UPDATE game SET positioning_rules = 0")
        con.commit()
    params = service.load_params(con)
    assert service.price_memory(con, params) is on
    page = service.handbook_page(con)
    entries = {d["code"]: d["tradeoff"] for g in page["groups"].values() for d in g}
    helps = {s.code: s.help for s in service.form_decisions(con, 3)}
    for text in (entries["1.1"], entries["1.5"], helps["1.1"], helps["1.5"]):
        assert ("fair" in text) is on
    db.set_game(con, open_round=1)
    service.process_round(con)
    db.set_game(con, open_round=2)
    world = db.load_world(con)
    assert len(world.teams["team_01"].price_gaps) == (1 if on else 0)
    rows = service.monthly_catalogue(con, "team_01", {})
    if on:
        fair = round(world.teams["team_01"].history[-1]["price_view"]["fair"], 2)
        for r in rows:
            assert r["fair"] == pytest.approx(float(params.sku(r["code"])["list_price"]) * fair)
    else:
        assert all(r["fair"] is None for r in rows)
    app = create_app(path)
    app.config["TESTING"] = True
    c = app.test_client()
    c.post("/login", data={"username": "team_01", "password": pw["team_01"]})
    c.post("/brief")
    html = c.get("/submit").data.decode()
    assert bool(re.search(r"<br>fair [\d,]+", html)) is on
    assert ("thought fair for your store last month" in re.sub(r"\s+", " ", html)) is on
