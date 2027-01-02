"""A finished game played again on the category rules, as a workbook.

The game is copied into memory, wound back to its set-up, and played forward
month by month with the decisions its teams submitted, set up by the same code
that ran it (service._prepare_month). Everything else about the game stays as
it was: its set-ups, parameter changes, rule switches, decision windows and
memo verdicts. The game itself is never written to.

It is played twice. Once with one shared market, as it was played: that run is
the control, and says how closely today's engine reproduces the game. Once with
each category as its own market (M7, category pools).
"""
from __future__ import annotations

import io
import json
import sqlite3
import statistics as st
from collections import Counter

from .. import scoring
from ..decisions import REGISTRY
from ..engine import run_round
from . import db, service

PILLARS = [("p1", "Profitability", "weight_profitability"),
           ("p2", "Growth", "weight_growth"),
           ("p3", "Customer value", "weight_customer_value"),
           ("p4", "Operations", "weight_operations"),
           ("p5", "Cash", "weight_cash"),
           ("p6", "Decision quality", "weight_decision_quality")]


# --- Playing it --------------------------------------------------------------------

def _copy(con):
    copy = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES,
                           check_same_thread=False)
    copy.row_factory = sqlite3.Row
    con.backup(copy)
    db.migrate(copy)               # an archive may predate today's columns
    return copy


def play(con, pools: bool, positioning: bool = False) -> dict:
    """The whole game again: {"world", "months", "score"}; nothing is saved."""
    from ..modules.m04_capability import WITHDRAWN
    copy = _copy(con)
    try:
        last = int(db.game(copy)["round"] or 0)
        sent_back = {int(r["round"]) for r in copy.execute(
            "SELECT DISTINCT round FROM stock_return WHERE reason = ?",
            (service.OFF_RANGE,))}
        with copy:
            copy.execute("DELETE FROM round_log")
            copy.execute("UPDATE game SET round = 0, open_round = NULL, pools_from = ?, "
                         "positioning_rules = ?, profit_scoring = MAX(profit_scoring, ?)",
                         (int(pools), int(positioning), int(positioning)))
        params, world, months = service.load_params(copy), None, []
        for m in range(1, last + 1):
            g = db.game(copy)
            if world is None:
                world = service.first_world(copy, params, g)
                # A lever withdrawn during the game never charged anyone here,
                # so there is nothing to pay back.
                world.withdrawn_refunded = frozenset(WITHDRAWN)
            if m in sent_back:
                # The stock the instructor sent back is whatever is off range
                # in this run, not the units counted in the other one.
                db.cancel_returns(copy, m, service.OFF_RANGE)
                service.schedule_off_range_returns(copy)
            submitted, _, how = service._prepare_month(copy, world, g, m)
            ctx = run_round(world, params, submitted, **how)
            db.save_round(copy, m, world, params.config_hash())
            db.set_game(copy, round=m)
            detail = ctx.get("share_detail") or {}
            months.append({
                "month": m,
                "market": dict(detail.get("category_pools") or {}),
                "won": {t: dict(c) for t, c in (detail.get("category_won") or {}).items()},
                "kept": dict(ctx.get("price_keep") or {}),
                "range": {t: list(x.active_skus or []) for t, x in world.teams.items()}})
        rejected = db.memo_rejected(copy)
        return {"world": world, "months": months,
                "score": _scores(world, params, rejected)}
    finally:
        copy.close()


def _scores(world, params, rejected) -> dict:
    return {t: scoring.final_score(x, params, world.teams, rejected)
            for t, x in world.teams.items() if len(x.history) >= 2}


def compare(con) -> dict | None:
    """The game as played, the control and the re-run, ready to write down."""
    g = db.game(con)
    world = db.load_world(con)
    if world is None or int(g["round"] or 0) < 2:
        return None
    params = service.load_params(con)
    played = {"world": world, "months": [],
              "score": _scores(world, params, db.memo_rejected(con))}
    return {"game": g, "params": params, "labels": service.team_labels(con, sorted(world.teams)),
            "played": played, "control": play(con, False), "new": play(con, True, True)}


# --- Reading it --------------------------------------------------------------------

def _rows(run: dict) -> dict:
    return {(int(h.get("round", i + 1)), tid): h
            for tid, t in run["world"].teams.items() for i, h in enumerate(t.history)}


def _pnl(h: dict, key: str) -> float:
    return float((h.get("pnl") or {}).get(key, 0.0) or 0.0)


def _figures(h: dict) -> list[float]:
    get = lambda k: float(h.get(k, 0.0) or 0.0)
    return [get("revenue_net"), get("orders"), _pnl(h, "contribution"), _pnl(h, "ebitda"),
            get("cash_balance"), get("market_share"), get("instock_rate"),
            get("lost_to_stockout")]


FIGURES = [("Net revenue", "pkr"), ("Orders", "int"), ("Contribution", "pkr"),
           ("EBITDA", "pkr"), ("Closing cash", "pkr"), ("Market share", "pct"),
           ("In stock", "pct"), ("Orders lost to empty shelves", "int")]


def control_check(data: dict) -> dict:
    """How closely the control reproduces the game: the widest gap in any
    team's orders each month, and the team."""
    was, now = _rows(data["played"]), _rows(data["control"])
    out = {}
    for (m, tid), h in was.items():
        a, b = float(h.get("orders") or 0.0), float(now[(m, tid)].get("orders") or 0.0)
        gap = abs(b - a) / max(a, 1.0)
        if gap >= out.get(m, (-1.0, ""))[0]:
            out[m] = (gap, tid)
    return out


# --- Writing it down ---------------------------------------------------------------

def workbook(con) -> tuple[bytes, str] | None:
    data = compare(con)
    if data is None:
        return None
    return _build(con, data), "rerun_on_positioning_rules.xlsx"


def _build(con, data: dict) -> bytes:
    import xlsxwriter
    from xlsxwriter.utility import xl_col_to_name as col

    from ..allocation import _formats

    buf = io.BytesIO()
    book = xlsxwriter.Workbook(buf, {"in_memory": True})
    f = _formats(book)
    wrap = lambda **kw: book.add_format({"font_name": "Arial", "font_size": 10, **kw})
    f["band"] = wrap(bold=True, align="center", bg_color="#EDEDF0", border=1,
                     border_color="#D5D5DA")
    f["t"] = wrap()
    f["pts"] = wrap(num_format='0.0;(0.0);0.0')
    f["dpts"] = wrap(num_format='+0.0;-0.0;0.0')
    f["dpct"] = wrap(num_format='+0.0%;-0.0%;0.0%')
    f["dint"] = wrap(num_format='+#,##0;-#,##0;0')
    f["note"] = wrap(italic=True, font_color="#6B6B76")       # one line, over the columns
    f["mon"] = wrap(num_format="0", align="left")
    f["yes"] = wrap(font_color="#006300", align="center")
    f["no"] = wrap(font_color="#D03B3B", bold=True, align="center")
    f["mid"] = wrap(align="center")

    labels, params = data["labels"], data["params"]
    tids = sorted(labels)
    n = len(tids)
    was, now, ctl = _rows(data["played"]), _rows(data["new"]), _rows(data["control"])
    months = sorted({m for m, _ in was})
    cats = sorted(data["new"]["months"][0]["market"],
                  key=lambda c: -data["new"]["months"][0]["market"][c])
    sku_cat = {s["code"]: s["category"] for s in params.skus}
    in_cat = Counter(sku_cat.values())
    gaps = control_check(data)
    exact = sum(1 for g, _ in gaps.values() if g <= 1e-6)

    def total(rows, tid, i):
        return sum(_figures(rows[(m, tid)])[i] for m in months)

    # Every sheet, in reading order; the text of the first depends on the rest.
    ws = {name: book.add_worksheet(name) for name in
          ("Read me", "Standings", "Months", "Categories", "Category months",
           "Score", "Set-up", "Decisions", "Checks")}

    # --- Months: the data the standings add up -------------------------------------
    s = ws["Months"]
    k = len(FIGURES)
    s.merge_range(0, 2, 0, 1 + k, "As played", f["band"])
    s.merge_range(0, 2 + k, 0, 1 + 2 * k, "Re-run on the new rules", f["band"])
    s.merge_range(0, 2 + 2 * k, 0, 6 + 2 * k, "Re-run less played, and why", f["band"])
    heads = (["Month", "Team"] + [x for x, _ in FIGURES] * 2
             + ["Net revenue", "Orders", "Customers accepting the price", "Brand standing",
                "Price against the market"])
    for c, h in enumerate(heads):
        s.write(1, c, h, f["h"])
    r = 2
    kept = {(x["month"], t): v for x in data["new"]["months"] for t, v in x["kept"].items()}
    for m in months:
        for tid in tids:
            a, b = _figures(was[(m, tid)]), _figures(now[(m, tid)])
            s.write(r, 0, m, f["mon"])
            s.write(r, 1, labels[tid], f["t"])
            for i, (_, kind) in enumerate(FIGURES):
                s.write(r, 2 + i, a[i], f[kind])
                s.write(r, 2 + k + i, b[i], f[kind])
            for j in (0, 1):
                s.write_formula(r, 2 + 2 * k + j,
                                f"={col(2 + k + j)}{r + 1}-{col(2 + j)}{r + 1}",
                                f["dint"], b[j] - a[j])
            s.write(r, 4 + 2 * k, kept.get((m, tid), 1.0), f["pct"])
            h = now[(m, tid)]
            s.write(r, 5 + 2 * k, h.get("standing") or 0.0, f["pct"])
            near = list((h.get("price_vs_market") or {}).values())
            s.write(r, 6 + 2 * k, sum(near) / len(near) if near else 1.0, f["pct"])
            r += 1
    last = r
    s.freeze_panes(2, 2)
    s.autofilter(1, 0, last - 1, len(heads) - 1)
    s.set_column(0, 0, 8)
    s.set_column(1, 1, 24)
    s.set_column(2, len(heads) - 1, 14)
    s.set_row(1, 42)

    # --- Standings -----------------------------------------------------------------
    s = ws["Standings"]
    s.write(0, 0, "Where each team finished, as played and on the new market rules", f["title"])
    s.write(1, 0, "Whole game, months 1 to "
            f"{months[-1]}. PKR. Ranked by the final score."
            + ("" if exact == len(months) else " Part of each change comes from engine updates "
               "made during the game: see Checks."), f["note"])
    groups = [("Rank", 3), ("Final score", 3), ("Net revenue, whole game", 3),
              ("Orders, whole game", 3), ("EBITDA, whole game", 2), ("Closing cash", 2),
              ("Ever insolvent", 2), ("Why orders moved", 5)]
    c = 1
    for title, w in groups:
        s.merge_range(3, c, 3, c + w - 1, title, f["band"])
        c += w
    heads = ["Team", "Played", "Re-run", "Places gained", "Played", "Re-run", "Change",
             "Played", "Re-run", "Change", "Played", "Re-run", "Change", "Played", "Re-run",
             "Played", "Re-run", "Played", "Re-run",
             "Market orders in the categories it sold", "Customers accepting the price",
             "Average price against the market", "Final brand standing",
             "What held standing back most"]
    for c, h in enumerate(heads):
        s.write(4, c, h, f["h"])
    sp = {t: (data["played"]["score"][t]["total"], data["new"]["score"][t]["total"])
          for t in tids}
    place = [{t: 1 + sum(1 for u in tids if sp[u][i] > sp[t][i]) for t in tids} for i in (0, 1)]
    market = Counter()
    reach = Counter()
    for x in data["new"]["months"]:
        for cat, orders in x["market"].items():
            market[cat] += orders
            for t in tids:
                if any(sku_cat[code] == cat for code in x["range"].get(t, [])):
                    reach[t] += orders
    top, bottom = 6, 5 + n
    span = lambda i: f"${col(i)}${top}:${col(i)}${bottom}"
    rng = lambda i: f"Months!${col(i)}$3:${col(i)}${last}"
    name_rng, month_rng = rng(1), rng(0)
    for row, tid in enumerate(sorted(tids, key=lambda t: place[1][t]), top - 1):
        x = row + 1
        s.write(row, 0, labels[tid], f["b"])
        for i in (0, 1):
            s.write_formula(row, 1 + i, f"=RANK({col(4 + i)}{x},{span(4 + i)})", f["int"],
                            place[i][tid])
            s.write(row, 4 + i, sp[tid][i], f["pts"])
        s.write_formula(row, 3, f"=B{x}-C{x}", f["dint"], place[0][tid] - place[1][tid])
        s.write_formula(row, 6, f"=F{x}-E{x}", f["dpts"], sp[tid][1] - sp[tid][0])
        for at, fig in ((7, 0), (10, 1)):
            a, b = total(was, tid, fig), total(now, tid, fig)
            fmt = f[FIGURES[fig][1]]
            s.write_formula(row, at, f"=SUMIFS({rng(2 + fig)},{name_rng},$A{x})", fmt, a)
            s.write_formula(row, at + 1, f"=SUMIFS({rng(2 + k + fig)},{name_rng},$A{x})", fmt, b)
            s.write_formula(row, at + 2, f"=IF({col(at)}{x}=0,0,{col(at + 1)}{x}/{col(at)}{x}-1)",
                            f["dpct"], b / a - 1 if a else 0)
        s.write_formula(row, 13, f"=SUMIFS({rng(5)},{name_rng},$A{x})", f["pkr"], total(was, tid, 3))
        s.write_formula(row, 14, f"=SUMIFS({rng(5 + k)},{name_rng},$A{x})", f["pkr"],
                        total(now, tid, 3))
        for at, base, rows in ((15, 6, was), (16, 6 + k, now)):
            s.write_formula(row, at, f"=SUMIFS({rng(base)},{name_rng},$A{x},{month_rng},"
                            f"{months[-1]})", f["pkr"], _figures(rows[(months[-1], tid)])[4])
        for at, run in ((17, "played"), (18, "new")):
            bad = data[run]["score"][tid]["insolvent"]
            s.write(row, at, "Yes" if bad else "No", f["no"] if bad else f["mid"])
        s.write(row, 19, reach[tid] / (sum(market.values()) or 1.0), f["pct"])
        won = sum(sum(m["won"].get(tid, {}).values()) for m in data["new"]["months"])
        s.write(row, 20, sum(m["kept"].get(tid, 1.0) * sum(m["won"].get(tid, {}).values())
                             for m in data["new"]["months"]) / won if won else 1.0, f["pct"])
        mine = [now[(m, tid)] for m in months]
        near = [st.mean(h["price_vs_market"].values()) for h in mine if h.get("price_vs_market")]
        s.write(row, 21, st.mean(near) if near else 1.0, f["pct"])
        s.write(row, 22, mine[-1].get("standing") or 0.0, f["pct"])
        parts = [h["standing_parts"] for h in mine if h.get("standing_parts")]
        if parts:
            mean = {k: st.mean(x[k] for x in parts) for k in parts[0]}
            low = min(mean, key=mean.get)
            s.write(row, 23, f"{low} ({mean[low]:.0%})", f["t"])
    x = bottom + 1
    s.write(x - 1, 0, "All teams", f["b"])
    for at, fig, rows in ((7, 0, was), (8, 0, now), (10, 1, was), (11, 1, now),
                          (13, 3, was), (14, 3, now)):
        s.write_formula(x - 1, at, f"=SUM({col(at)}{top}:{col(at)}{bottom})",
                        f[FIGURES[fig][1]], sum(total(rows, t, fig) for t in tids))
    for at, fig in ((9, 0), (12, 1)):
        a, b = (sum(total(rows, t, fig) for t in tids) for rows in (was, now))
        s.write_formula(x - 1, at, f"=IF({col(at - 2)}{x}=0,0,{col(at - 1)}{x}/{col(at - 2)}{x}-1)",
                        f["dpct"], b / a - 1 if a else 0)
    s.freeze_panes(5, 1)
    s.set_column(0, 0, 26)
    s.set_column(1, 6, 9)
    s.set_column(7, 16, 14)
    s.set_column(17, 18, 9)
    s.set_column(19, 23, 17)
    s.set_row(4, 42)

    # --- Category months, then the summary that adds them up ------------------------
    s = ws["Category months"]
    heads = ["Month", "Category", "Orders open to all"] + [labels[t] for t in tids] + ["AI rivals"]
    for c, h in enumerate(heads):
        s.write(0, c, h, f["h"])
    r = 1
    for x in data["new"]["months"]:
        for cat in cats:
            s.write(r, 0, x["month"], f["mon"])
            s.write(r, 1, cat.title(), f["t"])
            s.write(r, 2, x["market"][cat], f["int"])
            mine = [x["won"].get(t, {}).get(cat, 0.0) for t in tids]
            for c, v in enumerate(mine):
                s.write(r, 3 + c, v, f["int"])
            s.write_formula(r, 3 + n, f"=C{r + 1}-SUM(D{r + 1}:{col(2 + n)}{r + 1})", f["int"],
                            x["market"][cat] - sum(mine))
            r += 1
    cm_last = r
    s.freeze_panes(1, 2)
    s.autofilter(0, 0, cm_last - 1, 3 + n)
    s.set_column(0, 0, 8)
    s.set_column(1, 1, 12)
    s.set_column(2, 3 + n, 15)
    s.set_row(0, 30)

    s = ws["Categories"]
    s.write(0, 0, "Orders won in each category on the new rules, whole game", f["title"])
    s.write(1, 0, "First-time orders the new rules sent to each store, before empty "
            "shelves. Repeat orders come on top.", f["note"])
    heads = ["Category", "Share of the market", "Orders open to all"] + [labels[t] for t in tids] \
        + ["AI rivals"]
    for c, h in enumerate(heads):
        s.write(3, c, h, f["h"])
    cm = lambda i: f"'Category months'!${col(i)}$2:${col(i)}${cm_last}"
    all_orders = sum(market.values()) or 1.0
    tot = lambda t, cat: sum(m["won"].get(t, {}).get(cat, 0.0) for m in data["new"]["months"])
    first, end = 5, 4 + len(cats)
    for row, cat in enumerate(cats, 4):
        x = row + 1
        s.write(row, 0, cat.title(), f["b"])
        s.write_formula(row, 1, f"=C{x}/SUM(C${first}:C${end})", f["pct"], market[cat] / all_orders)
        vals = [market[cat]] + [tot(t, cat) for t in tids]
        vals.append(market[cat] - sum(vals[1:]))
        for c, v in enumerate(vals):
            s.write_formula(row, 2 + c, f"=SUMIFS({cm(2 + c)},{cm(1)},$A{x})", f["int"], v)
    s.write(end, 0, "All", f["b"])
    for c in range(2 + n):
        vals = (sum(market.values()) if c == 0 else
                sum(tot(tids[c - 1], cat) for cat in cats) if c <= n else
                all_orders - sum(tot(t, cat) for t in tids for cat in cats))
        s.write_formula(end, 2 + c, f"=SUM({col(2 + c)}{first}:{col(2 + c)}{end})", f["int"], vals)

    row = end + 3
    s.write(row, 0, "What each team sold in each category", f["title"])
    # Early engines kept no sales by product, so those months are left out of
    # both sides rather than counted on one.
    kept_sales = [m for m in months if all(
        any(p.get("net_sales") for p in (was[(m, t)].get("products") or []))
        or not was[(m, t)].get("orders") for t in tids)]
    left_out = [str(m) for m in months if m not in kept_sales]
    s.write(row + 1, 0, "Net sales, PKR, whole game"
            + (f" except month{'s' if len(left_out) > 1 else ''} {', '.join(left_out)}, which "
               "were recorded without sales by product" if left_out else "")
            + ". Products on sale are those in the range in the last month.", f["note"])
    heads = ["Team", "Category", "Products on sale", "Products in the category",
             "Net sales, played", "Net sales, re-run", "Change"]
    for c, h in enumerate(heads):
        s.write(row + 3, c, h, f["h"])

    def sales(rows, tid, cat):
        return sum(float(p.get("net_sales") or 0.0) for m in kept_sales
                   for p in (rows[(m, tid)].get("products") or []) if p.get("category") == cat)

    x = row + 4
    ends = data["new"]["months"][-1]["range"]
    for tid in tids:
        for cat in cats:
            a, b = sales(was, tid, cat), sales(now, tid, cat)
            s.write(x, 0, labels[tid], f["t"])
            s.write(x, 1, cat.title(), f["t"])
            s.write(x, 2, sum(1 for code in ends.get(tid, []) if sku_cat[code] == cat), f["int"])
            s.write(x, 3, in_cat[cat], f["int"])
            s.write(x, 4, a, f["pkr"])
            s.write(x, 5, b, f["pkr"])
            s.write_formula(x, 6, f"=F{x + 1}-E{x + 1}", f["dint"], b - a)
            x += 1
    s.set_column(0, 0, 26)
    s.set_column(1, 3 + n, 15)
    s.set_row(3, 30)
    s.set_row(row + 3, 30)

    # --- Score by pillar -----------------------------------------------------------
    s = ws["Score"]
    s.write(0, 0, "Final score by pillar", f["title"])
    s.write(1, 0, "Points. The maximum for each pillar is in row 5.", f["note"])
    s.write(3, 0, "", f["h"])
    s.write(4, 0, "Maximum", f["note"])
    c = 1
    for key, name, weight in PILLARS + [("total", "Total", None)]:
        s.merge_range(2, c, 2, c + 2, name, f["band"])
        for i, h in enumerate(("Played", "Re-run", "Change")):
            s.write(3, c + i, h, f["h"])
        s.write(4, c, params[weight] if weight else 100, f["pts"])
        for row, tid in enumerate(tids, 5):
            a, b = (float(data[run]["score"][tid][key]) for run in ("played", "new"))
            s.write(row, 0, labels[tid], f["b"])
            s.write(row, c, a, f["pts"])
            s.write(row, c + 1, b, f["pts"])
            s.write_formula(row, c + 2, f"={col(c + 1)}{row + 1}-{col(c)}{row + 1}", f["dpts"], b - a)
        c += 3
    s.freeze_panes(5, 1)
    s.set_column(0, 0, 26)
    s.set_column(1, c, 9)

    # --- Set-up, as submitted: with the decisions, enough to play the game again ----
    s = ws["Set-up"]
    for c, h in enumerate(("Team", "Choice", "What the team chose")):
        s.write(0, c, h, f["h"])
    r = 1
    for tid, rec in sorted(db.foundings(con).items()):
        for key, value in ((rec.get("config") or {}).items()):
            s.write(r, 0, labels.get(tid, tid), f["t"])
            s.write_string(r, 1, str(key), f["t"])
            s.write_string(r, 2, _text(value), f["t"])
            r += 1
    s.freeze_panes(1, 1)
    s.set_column(0, 1, 24)
    s.set_column(2, 2, 100)

    # --- Decisions, as submitted ---------------------------------------------------
    s = ws["Decisions"]
    for c, h in enumerate(("Month", "Team", "Code", "Decision", "What the team submitted")):
        s.write(0, c, h, f["h"])
    r = 1
    silent = []
    for m in months:
        sent = db.submissions(con, m)
        for tid in tids:
            if tid not in sent:
                silent.append((m, tid))
                continue
            for code in sorted(sent[tid], key=lambda x: [int(p) if p.isdigit() else 0
                                                         for p in str(x).split(".")]):
                value, spec = sent[tid][code], REGISTRY.get(code)
                s.write(r, 0, m, f["mon"])
                s.write(r, 1, labels[tid], f["t"])
                s.write_string(r, 2, str(code), f["t"])
                s.write(r, 3, spec.name if spec else "", f["t"])
                s.write_string(r, 4, _text(value), f["t"])
                r += 1
    s.freeze_panes(1, 2)
    s.autofilter(0, 0, max(r - 1, 1), 4)
    s.set_column(0, 0, 8)
    s.set_column(1, 1, 24)
    s.set_column(2, 2, 7)
    s.set_column(3, 3, 34)
    s.set_column(4, 4, 90)

    # --- Checks --------------------------------------------------------------------
    s = ws["Checks"]
    s.write(0, 0, "Does the replay reproduce the game?", f["title"])
    s.write(1, 0, "The same decisions on today's engine with the old shared market. Where it "
            "matches, only the market rules changed.", f["note"])
    for c, h in enumerate(("Month", "Matches the game as played?", "Largest gap in a team's orders",
                           "Team")):
        s.write(3, c, h, f["h"])
    r = 4
    for m in months:
        gap, tid = gaps[m]
        ok = gap <= 1e-6
        s.write(r, 0, m, f["mon"])
        s.write(r, 1, "Yes" if ok else "No", f["yes"] if ok else f["no"])
        s.write(r, 2, gap, f["pct"])
        s.write(r, 3, "" if ok else labels[tid], f["t"])
        r += 1
    r += 2
    s.write(r, 0, "How much of each team's change is the new market rules", f["title"])
    s.write(r + 1, 0, "Old market is the control run above. New rules = re-run less "
            "old market; engine updates = old market less played.", f["note"])
    heads = ["Team", "Score, played", "Score, old market today", "Score, re-run",
             "From engine updates", "From the new rules", "Revenue, played",
             "Revenue, old market today", "Revenue, re-run", "From engine updates",
             "From the new rules"]
    for c, h in enumerate(heads):
        s.write(r + 3, c, h, f["h"])
    s.set_row(r + 3, 42)
    r += 4
    for tid in tids:
        x = r + 1
        s.write(r, 0, labels[tid], f["b"])
        pts = [data[run]["score"][tid]["total"] for run in ("played", "control", "new")]
        rev = [total(rows, tid, 0) for rows in (was, ctl, now)]
        for c, (vals, fmt, dfmt) in ((1, (pts, "pts", "dpts")), (6, (rev, "pkr", "dint"))):
            for i, v in enumerate(vals):
                s.write(r, c + i, v, f[fmt])
            a, b, d = (col(c + i) for i in range(3))
            s.write_formula(r, c + 3, f"={b}{x}-{a}{x}", f[dfmt], vals[1] - vals[0])
            s.write_formula(r, c + 4, f"={d}{x}-{b}{x}", f[dfmt], vals[2] - vals[1])
        r += 1
    s.set_column(0, 0, 36)
    s.set_column(1, 10, 17)
    s.set_row(3, 30)
    r += 2
    s.write(r, 0, "How the game was set", f["title"])
    g = data["game"]
    pins = {k: g[k] for k in g.keys() if k.endswith("_from") or k in (
        "launch_order", "range_changes", "scaled_purchases", "setup_research", "capital",
        "engine_repairs", "cod_rules",
        "ai_aggression", "preset")}
    facts = [("Rule switches", _text(pins)), ("Game", g["name"]), ("Months played", months[-1]), ("Teams", n),
             ("AI rivals", g["ai_competitors"]), ("How teams started", str(g["start_mode"])),
             ("Starting capital, PKR", params["starting_cash"]),
             ("Parameters the instructor changed",
              ", ".join(f"{a} = {b:g}" for a, b in sorted(db.overrides(con).items())) or "none"),
             ("Team-months with nothing submitted", len(silent))]
    for i, (a, b) in enumerate(facts, r + 2):
        s.write(i, 0, a, f["t"])
        s.write(i, 1, b, f["int"] if isinstance(b, (int, float)) else f["t"])

    # --- Read me -------------------------------------------------------------------
    s = ws["Read me"]
    s.set_column(0, 0, 112)
    s.hide_gridlines(2)
    reproduces = (f"The control reproduces all {len(months)} months exactly, so every difference "
                  "in this file comes from the new rules." if exact == len(months) else
                  f"The control reproduces {exact} of {len(months)} months exactly. The engine was "
                  "updated during the game, so part of each difference is those updates; the "
                  "Checks sheet separates the two for every team.")
    lines = [
        (f"{g['name']}: played again on the new market rules", "title"), ("", None),
        ("The teams' own set-ups and monthly decisions, with orders shared out category by "
         "category instead of from one market. Nothing in the game itself was changed.", "txt"),
        ("", None), ("What changed in the rules", "b"),
        ("Each category is its own market. A store competes only in the categories it stocks, and "
         "wins more of one the more of its products it carries.", "txt"),
        ("Homecare is worth half of personal care, and homecare and hygiene orders hold about 3 "
         "items against 2. Both are assumptions.", "txt"),
        ("A price is judged against what the brand has earned. Quality, creatives, brand spending "
         "and delivery build a brand's standing over about four months; standing raises the price "
         "each segment accepts, up to 60% above the market. Above it, shoppers leave faster with "
         "each point.", "txt"),
        *([("Customers also remember. A price above what a store like that should charge loses "
            "few of them at first and more each month, for a year.", "txt")]
          if data["params"]["price_memory_strength"] > 0 else []),
        ("", None), ("How far to trust it", "b"), (reproduces, "txt"),
        ("Teams chose their stock, prices and spend for the old market. On the new one they would "
         "have seen different results and decided differently, so read this as a test of the "
         "rules, not as what the teams would have scored.", "txt"),
        ("", None), ("Sheets", "b"),
        ("Standings: rank, score, revenue, orders, EBITDA and cash for each team, both ways.", "txt"),
        ("Months: the same figures month by month. Standings adds these up.", "txt"),
        ("Categories: orders won and sales by category for each team. Category months has the "
         "detail.", "txt"),
        ("Score: the six pillars of the final score, both ways.", "txt"),
        ("Set-up: what each team chose before month 1.", "txt"),
        ("Decisions: everything each team submitted, as recorded. A month a team left blank ran "
         "on its earlier settings, as it did in the game.", "txt"),
        ("Checks: whether the replay reproduces the game, and how the game was set.", "txt"),
    ]
    for i, (text, kind) in enumerate(lines):
        if kind:
            s.write(i, 0, text, f[kind])
    ws["Standings"].activate()
    for sheet in ws.values():
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
    book.close()
    return buf.getvalue()


def _text(value) -> str:
    """A submitted value as it was stored, on one line."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)[:32000]
    return str(value)[:32000]
