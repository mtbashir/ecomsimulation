"""Flask app: team portal and instructor console.

Deliberately small and boring. Server-rendered HTML, no JavaScript build, one
SQLite file to back up. Nobody is on call during a class, so every destructive
action is reversible and the file-based escape hatch stays one click away.
"""
from __future__ import annotations

import os
import secrets
from functools import wraps
from pathlib import Path

from flask import (
    Flask, Response, abort, flash, g, jsonify, redirect, render_template,
    request, send_file, session, url_for,
)

from .. import cod, founding, naming, version
from .. import charts
from .. import targeting
from ..decisions import REGISTRY
from ..params import BandViolation
from . import briefing, compare, db, service, titlecase

# Saved by their own pages - market research (12.1) on the research desk,
# campaign setup (3.10) on the campaigns page - straight into the submission.
# The decision form has no field for them: it carries the saved value, and a
# draft's copy is stale the moment either page saves.
ELSEWHERE = ("12.1", targeting.DECISION)


def with_saved_elsewhere(decisions: dict, saved: dict) -> dict:
    """A draft's decisions with research and campaigns as last saved."""
    out = {k: v for k, v in decisions.items() if k not in ELSEWHERE}
    out.update({c: saved[c] for c in ELSEWHERE if c in saved})
    return out


# Round 0, in the order a founder actually decides things: who you are, who
# you sell to, what you sell, where it comes from, what you build it on, then
# what it costs and what you are promising. The engine does not care about the
# order; a student does.
FOUNDING_STAGES = [
    ("identity", "1. Who you are",
     "Start with the thing everything else has to be consistent with. A brand "
     "that says one thing and prices another converts badly."),
    ("market", "2. Who you sell to",
     "The shoppers you aim at, and where you sit on quality and price. Every "
     "team competes for the same five groups of shoppers; what you choose here "
     "decides which of them find you worth buying from. You can change price "
     "and quality later, but what customers think of you moves slowly."),
    ("offer", "3. What you sell, where it comes from, and what you charge",
     "Your opening range and the channel you sell it through. A wide range "
     "spreads your stock thin; a narrow one leaves demand on the table."),
    ("supply", "",
     "Sourcing is a decision per product, not one decision for the business. "
     "Local costs about 6% more and lands in nine days. Imported is about 9% "
     "cheaper, takes twenty-two days, ties up more cash in the pipeline, and "
     "is the line that hurts when the rupee moves. Dual-sourcing a product "
     "splits the difference on all four. Which products you put on which side "
     "is the judgement."),
    ("build", "4. What you build it on",
     "Your storefront, your warehouse and your payments. The capex is paid now "
     "and is not refundable, so what you choose here constrains what you can "
     "spend on customers for months."),
    ("money", "5. Where the money and the people go",
     "Your starting capital, split four ways, and the people you hire. The "
     "floors and ceilings exist because an all-in bet on stock puts most teams "
     "out of cash by month three."),
    ("plan", "6. What you are promising",
     "Write down the targets you expect to hit - you will be asked to explain "
     "the variance against them at the end."),
]

TIER_CHOICES = [
    ("value", "Value", "Lower price, thinner margin, "
                       "higher volume"),
    ("mainstream", "Mainstream", "The middle of the market on every dimension"),
    ("premium", "Premium", "Higher price and margin, better ratings, "
                           "slower growth"),
]
MODEL_CHOICES = [
    ("d2c", "Own site only (D2C)",
     "The most visits to your own site: about 12% more than Hybrid."),
    ("hybrid", "Hybrid",
     "The usual number of visits to your own site. Listing on the marketplace "
     "is a separate monthly decision."),
    ("marketplace_first", "Marketplace first",
     "About 18% fewer visits to your own site than Hybrid. This choice does not "
     "list you: selling on the marketplace is a separate monthly decision."),
]
SOURCING_CHOICES = [
    ("local", "Local", "Costs about 6% more, arrives in 9 days, no currency risk"),
    ("mixed", "Mixed", "Baseline cost, 14 days, some currency exposure"),
    ("import", "Import", "About 9% cheaper, 22 days, fully exposed to the rupee"),
]
STACK_CHOICES = [
    ("basic", "Basic platform",
     "PKR 400,000 up front. Live immediately. Your site experience cannot get "
     "better than mediocre."),
    ("standard", "Standard platform",
     "PKR 1,200,000 up front. Live immediately. Room to improve the experience."),
    ("custom", "Custom build",
     "PKR 2,800,000 up front. Live immediately, but it starts as the weakest "
     "site. Website spending can then take it higher than the others."),
]
FULFILMENT_CHOICES = [
    ("3pl", "Third-party logistics",
     "No up-front cost."),
    ("own", "Own warehouse",
     "PKR 2,400,000 up front. It does not lower your cost per order or add "
     "capacity: your monthly share of orders shipped through 3PL sets both."),
]
GATEWAY_CHOICES = [
    ("A", "Gateway A - balanced", "91% of online payments succeed"),
    ("B", "Gateway B - least reliable", "84% of online payments succeed"),
    ("C", "Gateway C - most reliable", "96% of online payments succeed"),
]

SEGMENT_DRIVERS = {
    "w_price": "price", "w_quality": "quality", "w_delivery": "fast delivery",
    "w_availability": "things being in stock", "w_brand": "the brand",
    "w_fit": "range",
}


def _segment_driver(seg) -> str:
    """The one thing this segment weights most, in plain words."""
    key = max(SEGMENT_DRIVERS, key=lambda k: float(seg.get(k, 0)))
    return SEGMENT_DRIVERS[key]


def _segment_loyalty(seg) -> str:
    """Whether they come back, said without a number nobody can calibrate."""
    p = float(seg["repeat_propensity"])
    if p >= 1.3:
        return "comes back far more often than average"
    if p >= 1.0:
        return "comes back about as often as average"
    if p >= 0.6:
        return "comes back less often than average"
    return "rarely comes back"


GROUP_NAMES = {
    "G1": "Assortment & product", "G2": "Pricing", "G3": "Marketing",
    "G4": "Channel", "G5": "Site & experience", "G6": "CRM & retention",
    "G7": "Supply & procurement", "G8": "Fulfilment", "G9": "Payments",
    "G10": "Customer service", "G11": "Technology & AI", "G12": "Finance & research",
}


def create_app(database: str | Path | None = None) -> Flask:
    app = Flask(__name__)
    path = Path(database or os.environ.get("ECOMSIM_DB", "game.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    app.config["DATABASE"] = str(path)

    # A stable secret keeps sessions alive across restarts. Without one set,
    # every restart silently signs everyone out mid-class, so fall back to a
    # key persisted beside the database rather than a fresh one each boot.
    app.secret_key = os.environ.get("ECOMSIM_SECRET") or _persistent_secret(path)

    if os.environ.get("ECOMSIM_BEHIND_PROXY"):
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                          SESSION_COOKIE_SAMESITE="Lax")

    _autoinit(path)

    @app.before_request
    def _open_db():
        g.db = db.connect(app.config["DATABASE"])

    @app.teardown_request
    def _close_db(exc):
        for key in ("db", "past_db"):
            con = g.pop(key, None)
            if con is not None:
                con.close()

    @app.context_processor
    def _inject():
        out = {"game": db.game(g.db), "user": session.get("user"),
               "role": session.get("role"), "group_names": GROUP_NAMES}
        if session.get("role") == "admin":
            # Which engine and rules this game runs on, on every admin page.
            out["engine_label"] = version.rules_label(db.rules_from(g.db))
        return out

    @app.after_request
    def _title_case(response):
        """Headings, menu items, labels and buttons in Title Case, on every
        page - templates and generated reports alike (see titlecase.py)."""
        if response.mimetype == "text/html" and not response.direct_passthrough \
                and not response.is_streamed:
            response.set_data(titlecase.html(response.get_data(as_text=True)))
        return response

    app.add_template_filter(titlecase.tc, "tc")
    register_routes(app)
    return app


def _is_ai(name: str | None) -> bool:
    """A team named as AI-run ("AI Team", "AI Rivals")."""
    import re
    return bool(name) and bool(re.search(r"\bAI\b", name))


def _persistent_secret(db_path: Path) -> str:
    key_file = db_path.parent / ".secret_key"
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_hex(32)
    key_file.write_text(key)
    try:
        key_file.chmod(0o600)
    except OSError:
        pass          # Windows and some mounts do not support it; not fatal
    return key


def _autoinit(path: Path) -> None:
    """Create the game on first boot of a hosted deploy.

    There is no shell on a managed host, so the first boot reads its setup from
    the environment and stores the generated team passwords for one-time
    collection in the Teams page.
    """
    if path.exists():
        con = db.connect(path)
        with con:
            db.migrate(con)
        con.close()
        return
    teams = int(os.environ.get("ECOMSIM_TEAMS", 8))
    db.init(
        path,
        name=os.environ.get("ECOMSIM_NAME", "E-Commerce Simulation"),
        teams=teams,
        preset=os.environ.get("ECOMSIM_PRESET", "advanced"),
        rounds=int(os.environ.get("ECOMSIM_ROUNDS", 12)),
        start_mode=os.environ.get("ECOMSIM_START_MODE", "founding"),
        admin_password=os.environ.get("ECOMSIM_ADMIN_PASSWORD")
        or secrets.token_urlsafe(12),
    )


# --- Auth ---------------------------------------------------------------------

def role_home(role: str | None) -> str:
    """Where a signed-in user of this role belongs."""
    return url_for("admin") if role == "admin" else url_for("home")


def login_required(role: str | None = None):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if "user" not in session:
                return redirect(url_for("login", next=request.path))
            if role and session.get("role") != role:
                abort(403)
            return fn(*a, **kw)
        wrapper._required_role = role
        return wrapper
    return deco


def _shares_changed(raw: dict, shown: dict) -> bool:
    """Whether a submitted mix differs from the one the form showed."""
    for key, typed in raw.items():
        try:
            got = float(str(typed).replace("%", "").strip() or 0) / 100
        except ValueError:
            return True
        if abs(got - float(shown.get(key, 0.0) or 0.0)) > 0.005:
            return True
    return False


def _endpoint_role(app: Flask, path: str) -> str | None:
    """The role a path demands, or None if it is open to any signed-in user."""
    try:
        endpoint, _ = app.url_map.bind("localhost").match(path, method="GET")
    except Exception:
        return "__unroutable__"
    return getattr(app.view_functions.get(endpoint), "_required_role", None)


def safe_next(app: Flask, target: str | None, role: str | None) -> str | None:
    """Validate a ``next`` parameter: same-site, routable, and open to *role*.

    Anything else is dropped so the caller falls back to the role's home page.
    Without the role check an admin who lands on ``/`` first is bounced to
    ``/login?next=/`` and then straight back to a team-only page.
    """
    if not target:
        return None
    # Same-site only: one leading slash, no scheme, no protocol-relative "//",
    # no backslash (some browsers normalise it to "/").
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    path = target.split("?", 1)[0].split("#", 1)[0]
    required = _endpoint_role(app, path)
    if required == "__unroutable__":
        return None
    if required is not None and required != role:
        return None
    return target


def register_routes(app: Flask) -> None:

    @app.before_request
    def _same_game():
        """Sign out anyone whose sign-in belongs to a game since replaced.

        Team usernames repeat from game to game, so without this a student from
        last term's cohort would still be signed in as team_01 of this one. A
        sign-in from before games had epochs counts as the first game.
        """
        if "user" in session and \
                session.get("epoch", 0) != db.game(g.db)["epoch"]:
            session.clear()

    @app.context_processor
    def nav_state():
        """What the shell needs, on every page, without each route saying so."""
        theme = session.get("theme") or "consulytics"
        if "user" not in session:
            return {"nav_at": request.endpoint, "open_count": 0, "theme": theme}
        # Every page names a team the same way: "Team 3 · MUSE" (ecomsim.naming).
        names = service.team_labels(g.db)
        if session.get("role") != "team":
            return {"nav_at": request.endpoint, "open_count": 0, "theme": theme,
                    "themes": db.THEMES, "team_names": names}
        game = db.game(g.db)
        count = len(service.form_decisions(g.db, game["open_round"])) \
            if game["open_round"] else 0
        tid = session["team_id"]
        return {"nav_at": request.endpoint, "open_count": count, "theme": theme,
                "themes": db.THEMES, "team_names": names,
                "brand": service.brands(g.db).get(tid) or None,
                "me_label": names.get(tid) or naming.label(tid),
                "rankings_upto": db.rankings_published(g.db, game["round"] or 0)}


    @app.route("/login", methods=["GET", "POST"])
    def login():
        if "user" in session and request.method == "GET":
            return redirect(safe_next(app, request.args.get("next"),
                                      session.get("role"))
                            or role_home(session.get("role")))
        if request.method == "POST":
            row = db.authenticate(g.db, request.form.get("username", ""),
                                  request.form.get("password", ""))
            if row is None:
                flash("Wrong username or password.", "error")
            else:
                session.update(user=row["username"], role=row["role"],
                               team_id=row["team_id"], name=row["display_name"],
                               theme=row["theme"] or "consulytics",
                               epoch=db.game(g.db)["epoch"])
                with g.db:
                    db.log(g.db, row["username"], "auth.login", "")
                dest = safe_next(app, request.args.get("next"), row["role"])
                return redirect(dest or role_home(row["role"]))
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # --- Team portal ----------------------------------------------------------

    @app.route("/")
    @login_required()
    def home():
        # The front door. An instructor who types the bare URL lands here, so
        # send them on to their own console rather than refusing the page.
        if session.get("role") != "team":
            return redirect(url_for("admin"))

        # Nobody should meet a decision form before they have been told what
        # the game is. First sign-in goes to the brief, once.
        me = db.account(g.db, session["user"])
        if me is not None and me["briefing_seen_at"] is None:
            return redirect(url_for("brief"))

        game = db.game(g.db)
        tid = session["team_id"]
        open_round = game["open_round"]
        founding = db.founding(g.db, tid)
        setting_up = (game["start_mode"] == "founding" and game["round"] == 0)
        heading, note = briefing.round_note(
            0 if setting_up else (open_round or game["round"] or 1),
            game["total_rounds"])

        submitted = (db.submission(g.db, open_round, tid) is not None
                     if open_round else False)
        return render_template(
            "team_home.html",
            capital=service.endowment(g.db)["capital"],
            open_round=open_round,
            setting_up=setting_up,
            founding_done=bool(founding and founding["submitted_at"]),
            founding_started=founding is not None,
            heading=heading, note=note,
            submitted=submitted,
            rounds=list(range(1, game["round"] + 1)),
            workbook_round=next((r for r in range(game["round"], 0, -1)
                                 if _team_workbook_ok(r)), None),
            position=service.company_position(g.db, tid),
            research=_research_bought(g.db, tid, game["round"]),
            kpis=service.headline_kpis(g.db, tid),
            funnel=service.funnel_now(g.db, tid),
            meters=service.plan_meters(g.db, tid),
            agenda=service.agenda(g.db, tid),
            standings=service.standings(g.db, tid),
            spark=charts.sparkline,
            steps=_steps(g.db, tid, game, submitted),
        )

    def _steps(con, team_id, game, submitted):
        """Read results, review research, set decisions, submit. Where you are
        in that is read off what you have actually done."""
        read = bool(game["round"])
        research = bool((db.submission(con, game["round"], team_id) or {}).get("12.1"))
        entered = submitted
        done = [read, research or read, entered, entered]
        labels = ["Read results", "Review research", "Set decisions", "Submit"]
        links = [url_for("results", round_=game["round"]) if game["round"] else None,
                 url_for("research"), url_for("submit"), url_for("submit")]
        out, hit_current = [], False
        for i, (label, ok, href) in enumerate(zip(labels, done, links), 1):
            state = "done" if ok else ("now" if not hit_current else "")
            if state == "now":
                hit_current = True
            out.append({"n": i, "label": label, "state": state, "href": href})
        return out

    def _differs(typed: str, standing: float) -> bool:
        """Did the team actually change this price, or just leave it sitting?"""
        try:
            return abs(float(typed.replace(",", "")) - float(standing)) > 0.5
        except ValueError:
            return True

    def _research_bought(con, team_id, upto_round):
        """The distinct studies this team holds, most recent reading first.

        Distinct, not one row per purchase: a team that re-buys MR-09 every
        month holds one study, not six, and the dashboard card counts what it
        can read rather than what it has spent.
        """
        params = service.load_params(con)
        by_code = {s["code"]: s for s in params.studies}
        out, seen = [], set()
        for rnd in range(upto_round, 0, -1):
            for code in (db.submission(con, rnd, team_id) or {}).get("12.1", []):
                row = by_code.get(code)
                if row and code not in seen:
                    seen.add(code)
                    out.append({"round": rnd, "name": row["name"],
                                "price": float(row["price"]), "code": code})
        config = (db.founding(con, team_id) or {}).get("config", {}) or {}
        if db.setup_research(con):
            for code in config.get("research", []):
                row = by_code.get(code)
                if row and code not in seen:
                    seen.add(code)
                    out.append({"round": 0, "name": row["name"], "code": code,
                                "price": float(row["price"])
                                * founding.FOUNDING_RESEARCH_DISCOUNT})
        return out

    @app.get("/research")
    @login_required("team")
    def research():
        """What the studies you paid for actually say.

        Research buys no advantage. It cannot raise a number or win a customer;
        the only thing it does is tell you whether the decision you are about to
        take is the right one. Everything that moves is still the team's call.
        """
        return render_template(
            "research.html",
            desk=service.research_desk(g.db, session["team_id"]),
            game=db.game(g.db))


    @app.get("/handbook")
    @login_required()
    def handbook():
        """Every decision: what it does, the trade-off, where it shows up in
        the report, and the mistake teams usually make."""
        return render_template("handbook.html", hb=service.handbook_page(g.db))

    @app.get("/guide/marketing")
    @login_required()
    def guide_marketing():
        """How to read the campaign numbers, aim a budget, and run a test that
        can actually tell you something. Open to instructors too."""
        return render_template(
            "guide_marketing.html",
            g_=service.marketing_guide(g.db, session.get("team_id")))

    @app.get("/guide/scoring")
    @login_required()
    def guide_scoring():
        """The published scorecard: pillars, measures and anchors, rendered
        from the table the engine scores against."""
        rf = db.rules_from(g.db)
        return render_template("guide_scoring.html", pillars=service.scoring_guide(g.db),
                               rules_from=rf, profit=db.profit_scoring(g.db))

    @app.get("/campaigns")
    @login_required("team")
    def campaigns():
        """How the Meta, TikTok and Google budgets are spent, beside what last
        month's campaigns actually did. The budgets themselves stay on the
        decision form: this page never changes how much is spent."""
        return render_template(
            "campaigns.html", desk=service.campaign_desk(g.db, session["team_id"]))

    @app.post("/campaigns")
    @login_required("team")
    def campaigns_save():
        desk = service.campaign_desk(g.db, session["team_id"])
        if not desk["can_edit"]:
            flash("Campaign setup is not open this month.", "error")
            return redirect(url_for("campaigns"))
        rnd, tid = desk["open_round"], session["team_id"]
        current = dict(db.submission(g.db, rnd, tid) or {})
        if request.form.get("action") == "broad":
            # An empty list, not a missing key: broad is a setting that carries
            # forward, where a missing key would inherit last month's campaigns.
            value, errors = [], []
        else:
            value, errors, typed = service.campaign_form(
                request.form, [r["code"] for r in desk["shelf"]])
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("campaigns.html", desk=service.campaign_desk(
                g.db, tid, draft=typed)), 400
        current[targeting.DECISION] = value
        db.submit(g.db, rnd, tid, current, session["user"])
        _settle_draft(rnd, tid)
        with g.db:
            db.log(g.db, session["user"], "campaigns",
                   f"r{rnd}: {service.campaign_summary(value)}")
        flash(f"Campaigns saved for month {rnd}: "
              f"{service.campaign_summary(value)}. They run until you change them.",
              "ok")
        return redirect(url_for("campaigns"))

    def _cash_check(rnd, tid, values, standing, specs):
        """The month's cash balance, and why it refuses the month if it does.
        A team that cannot apply for a loan this month (the window is held
        shut) is not refused for want of one."""
        bal = service.cash_balance(g.db, tid, rnd, values, standing)
        can_borrow = any(s.code == "12.6" for s in specs)
        if bal and not bal["fits"] and (can_borrow or not bal["loans"]):
            return bal, service.cash_refusal(bal)
        return bal, None

    def _settle_draft(rnd, tid):
        """Check a draft the cash refused again, after the research desk or the
        campaigns page saved: with the studies or campaigns now saved it may
        fit, and is then submitted, as the form's next save would. Otherwise
        the draft keeps them too, with the refusal brought up to date."""
        pending = db.draft(g.db, rnd, tid)
        if not pending:
            return
        values = with_saved_elsewhere(pending["decisions"],
                                      db.submission(g.db, rnd, tid) or {})
        standing = service.standing_values(g.db, tid, rnd)
        _, refusal = _cash_check(rnd, tid, values, standing,
                                 service.form_decisions(g.db, rnd))
        if refusal:
            db.save_draft(g.db, rnd, tid, values, refusal)
        else:
            db.submit(g.db, rnd, tid, values, session["user"])
            db.clear_draft(g.db, rnd, tid)

    @app.post("/research/commission")
    @login_required("team")
    def commission():
        """Order this month's studies, from the page that shows what they say.

        The order replaces the month's list rather than adding to it, so
        un-ticking a study is how you cancel it. Nothing is charged until the
        instructor runs the month, which is why a team may change its mind as
        often as it likes while the round is open.
        """
        game = db.game(g.db)
        rnd = game["open_round"]
        if not rnd:
            flash("Submissions are closed, so nothing can be commissioned.",
                  "error")
            return redirect(url_for("research"))

        tid = session["team_id"]
        params = service.load_params(g.db)
        gone = service.withdrawn_studies(g.db)
        allowed = {s["code"]: int(s["min_round"]) for s in params.studies
                   if s["code"] not in gone}
        wanted, refused = [], []
        for code in request.form.getlist("study"):
            if code not in allowed:
                continue
            if allowed[code] > rnd:
                refused.append(code)
                continue
            wanted.append(code)

        current = dict(db.submission(g.db, rnd, tid) or {})
        if wanted:
            current["12.1"] = wanted
        else:
            current.pop("12.1", None)
        db.submit(g.db, rnd, tid, current, session["user"])
        _settle_draft(rnd, tid)
        with g.db:
            db.log(g.db, session["user"], "commission",
                   f"r{rnd}: {len(wanted)} studies")

        for code in refused:
            flash(f"{code} does not open until month {allowed[code]}.", "error")
        if wanted:
            cost = sum(float(s["price"]) for s in params.studies
                       if s["code"] in wanted)
            flash(f"{len(wanted)} stud{'y' if len(wanted) == 1 else 'ies'} "
                  f"commissioned for month {rnd}, PKR {cost:,.0f}. It is "
                  f"charged when the month is run, and the findings land here.",
                  "ok")
        elif not refused:
            flash("Nothing commissioned for this month.", "ok")
        return redirect(url_for("research"))


    @app.route("/brief", methods=["GET", "POST"])
    @login_required("team")
    def brief():
        """The rules, the market and the marking scheme, on one page."""
        game = db.game(g.db)
        if request.method == "POST":
            db.mark_briefing_seen(g.db, session["user"])
            return redirect(url_for("home"))
        me = db.account(g.db, session["user"])
        config = (db.founding(g.db, session["team_id"]) or {}).get("config", {})
        brand = config.get("brand_name")
        return render_template(
            "brief.html", profit=db.profit_scoring(g.db), rules_from=db.rules_from(g.db),
            rules=briefing.RULES, market=briefing.MARKET,
            pillars=briefing.pillars(db.profit_scoring(g.db)), endowment=service.endowment(g.db),
            setting_up=(game["start_mode"] == "founding" and game["round"] == 0),
            first_time=(me is not None and me["briefing_seen_at"] is None),
            objectives=founding.OBJECTIVES,
            team_number=naming.number(session["team_id"]),
            company_name=config.get("company_name", ""),
            brand_name=brand if brand and brand != "Unnamed" else "",
            objective=config.get("objective", ""),
            studies="eighteen" if service.withdrawn_studies(g.db) else "twenty",
            handbook=service.HANDBOOK)

    @app.route("/company")
    @login_required("team")
    def company():
        """What you have: stock, cash, catalogue, people, capabilities."""
        tid = session["team_id"]
        return render_template(
            "company.html", position=service.company_position(g.db, tid),
            endowment=service.endowment(g.db), game=db.game(g.db))

    @app.route("/found", methods=["GET", "POST"])
    @login_required("team")
    def found():
        """Round 0. Set the business up, in the order you would really do it.

        Save as often as you like and watch the projection move. Submitting is
        the commitment, and it stays open until the instructor closes setup.
        """
        game = db.game(g.db)
        if game["start_mode"] != "founding":
            flash("This game starts from a running business - there is no "
                  "setup round.", "error")
            return redirect(url_for("home"))
        if game["round"] > 0:
            flash("Setup is closed. Trading has started.", "error")
            return redirect(url_for("home"))

        tid = session["team_id"]
        params = service.load_params(g.db)
        record = db.founding(g.db, tid)

        if request.method == "POST":
            f = service.founding_from_form(request.form, params)
            # Studies are bought by their own button and stay bought: a team
            # cannot read one and then un-tick it.
            action = request.form.get("action")
            held = [c for c in ((record or {}).get("config") or {}).get("research", [])
                    if c in founding.FOUNDING_RESEARCH]
            ticked = [c for c in f.research
                      if c in founding.FOUNDING_RESEARCH and c not in held]
            buying = action == "research"
            f.research = held + (ticked if buying else [])
            problems = founding.validate(f, params)
            committing = action == "submit"
            if ticked and not buying:
                flash("The studies you ticked were not bought. Use the button under "
                      "them if you want them.", "error")
            if problems and committing:
                for problem in problems:
                    flash(problem, "error")
            else:
                # Buying a study does not take back a set-up already submitted.
                stands = bool(buying and not problems and record
                              and record["submitted_at"])
                db.save_founding(g.db, tid, service.founding_to_dict(f),
                                 session["user"], submitted=committing or stands)
                with g.db:
                    db.log(g.db, session["user"],
                           "founding.submit" if committing else "founding.save",
                           f.brand_name)
                if committing:
                    flash("Your business is set up. You can still change it "
                          "until the instructor closes setup.", "ok")
                    return redirect(url_for("home"))
                if buying and ticked:
                    with g.db:
                        db.log(g.db, session["user"], "founding.research",
                               ", ".join(ticked))
                    flash("Bought. What the study says is below.", "ok")
                elif buying:
                    flash("Tick a study first.", "error")
                else:
                    flash("Draft saved. The projection below is from what you have "
                          "chosen so far.", "ok")
            record = db.founding(g.db, tid) or {"config": service.founding_to_dict(f),
                                                "submitted_at": None}
            current = f
        else:
            current = (service.founding_from_dict(record["config"], params)
                       if record else founding.Founding.default(params))

        # The launch order the set-up places, quoted from this draft's range.
        launch, budget = None, service.shopper_budget(g.db, params, 1)
        if db.launch_order(g.db) and current.assortment:
            alloc, cost = founding.launch_order(
                current, params, pools=db.category_pools(g.db, 1), budget=budget)
            launch = {"units": sum(alloc.values()), "cost": cost,
                      "terms": params["supplier_terms_days"]}
        return render_template(
            "found.html", f=current, params=params,
            stages=FOUNDING_STAGES,
            categories=founding.CATEGORIES,
            tiers=TIER_CHOICES, models=MODEL_CHOICES,
            sourcing=SOURCING_CHOICES, stacks=STACK_CHOICES,
            fulfilment=FULFILMENT_CHOICES, gateways=GATEWAY_CHOICES,
            segments=params.segments, skus=params.skus,
            catalogue=service.product_catalogue(
                params, current, db.category_pools(g.db, 1)),
            blended=service.blended_margin(
                service.product_catalogue(
                params, current, db.category_pools(g.db, 1))),
            seg_driver=_segment_driver, seg_loyalty=_segment_loyalty,
            studies=[st for st in params.studies
                     if st["code"] in founding.FOUNDING_RESEARCH],
            research_discount=founding.FOUNDING_RESEARCH_DISCOUNT,
            findings=service.setup_findings(g.db, tid),
            evidence=db.setup_research(g.db),
            pools=db.category_pools(g.db, 1),
            positioning=db.positioning_rules(g.db), budget=budget,
            capital=params["starting_cash"], repairs=db.engine_repairs(g.db),
            payroll=params["payroll_base"],
            launch=launch,
            preview=service.founding_preview(g.db, current),
            problems=founding.validate(current, params),
            submitted=bool(record and record["submitted_at"]))

    @app.route("/submit", methods=["GET", "POST"])
    @login_required("team")
    def submit():
        game = db.game(g.db)
        rnd = game["open_round"]
        if not rnd:
            flash("Submissions are closed. The instructor will open the next round.",
                  "error")
            return redirect(url_for("home"))

        tid = session["team_id"]
        # Discounting is set per product in the range grid now, so the single
        # site-wide lever no longer gets a tile of its own. The engine still
        # reads it - it is what the file runner and the archetypes use.
        specs = service.form_decisions(g.db, rnd)
        # 12.1 keeps its tile - it is a decision, and the red bar has to say
        # whether it was taken - but the tile is a link to the research desk,
        # so the form carries no field for it and must not be able to clear it
        # (ELSEWHERE).
        # Positioning comes before pricing: what you claim to be decides what
        # your prices are allowed to say.
        specs.sort(key=lambda s: (int(s.group[1:]), s.code != "1.5",
                                  tuple(int(p) for p in s.code.split("."))))
        saved = db.submission(g.db, rnd, tid) or {}
        current = saved
        # Changes that could not be submitted (the month did not fit its cash)
        # are kept as a draft: the form reopens with them, not the older save -
        # except research and campaigns, which their own pages save.
        pending = db.draft(g.db, rnd, tid)
        if pending:
            current = with_saved_elsewhere(pending["decisions"], saved)
        previous = db.submission(g.db, rnd - 1, tid) or {}
        # Rules v2: what each lever runs on if left alone (last month's
        # setting). Empty before v2, when a blank lever runs on its default.
        standing = service.standing_values(g.db, tid, rnd)
        keeps = rnd >= db.rules_from(g.db)
        params = service.load_params(g.db)
        # Readable choices for every lever backed by a reference table, so the
        # form can offer names and prices instead of codes.
        catalogues = {
            s.code: service.catalogue_options(
                params, s.catalogue, service.withdrawn_studies(g.db))
            for s in specs if s.catalogue
        }

        if request.method == "POST":
            # Every change on the form is saved as it is made (autosave); the
            # Submit button saves too, and says so. Both take the same path.
            autosave = request.form.get("_autosave") == "1"
            values, errors = {}, []
            for spec in specs:
                if spec.code in ELSEWHERE:
                    continue
                if spec.kind == "bundles":
                    raw = {}
                    for row in service.bundle_rows(g.db, tid, current):
                        code = row["code"]
                        if not request.form.get(f"bundle_{code}"):
                            continue
                        price = (request.form.get(f"bundleprice_{code}") or "").strip()
                        raw[code] = {"price": price} if price else {}
                    raw = raw or None
                elif spec.kind == "grid":
                    raw = {}
                    for row in service.monthly_catalogue(g.db, tid, current):
                        code = row["code"]
                        price = (request.form.get(f"price_{code}") or "").strip()
                        source = (request.form.get(f"sourcing_{code}") or "").strip()
                        disc = (request.form.get(f"discount_{code}") or "").strip()
                        cell = {}
                        if disc and _differs(disc, row["discount"] * 100):
                            cell["discount"] = disc
                        # Only a real change counts. Re-submitting the standing
                        # price should not read as a decision the team took.
                        if price and _differs(price, row["standing"]):
                            cell["price"] = price
                        if source and source != row["sourcing"]:
                            cell["sourcing"] = source
                        if cell:
                            raw[code] = cell
                    raw = raw or None
                elif spec.kind == "shares":
                    raw = {o["value"]: request.form.get(f"{spec.code}__{o['value']}", "")
                           for o in catalogues.get(spec.code, [])}
                    if not any(v.strip() for v in raw.values()):
                        raw = None
                    elif spec.code not in current and not _shares_changed(
                            raw, standing.get(spec.code)
                            or service.default_shares(params, spec.catalogue)):
                        # The boxes arrive filled in; re-sending the mix already
                        # running is not a decision the team took.
                        raw = None
                elif spec.kind == "range":
                    raw = {"add": request.form.getlist("range_add"),
                           "drop": request.form.getlist("range_drop")}
                elif (spec.code == service.PURCHASE
                      and request.form.get("buy_mode") == "lines"):
                    # Stock bought product by product; a blank line buys none.
                    raw = {row["code"]: request.form.get(f"buy_{row['code']}") or ""
                           for row in service.monthly_catalogue(g.db, tid, current)}
                    if not any(v.strip() for v in raw.values()):
                        raw = None
                elif spec.code == "7.6":
                    # Stock sent back product by product; a blank line sends none.
                    raw = {row["code"]: request.form.get(f"ret_{row['code']}") or ""
                           for row in service.monthly_catalogue(g.db, tid, current)}
                    if not any(v.strip() for v in raw.values()):
                        raw = None
                elif spec.code in service.LIST_DECISIONS:
                    raw = request.form.getlist(spec.code)
                else:
                    raw = request.form.get(spec.code)
                try:
                    value = service.coerce(spec.code, raw)
                except (ValueError, TypeError):
                    errors.append(f"{spec.name}: {raw!r} is not a number")
                    continue
                if value is None or value == [] or value == {}:
                    continue           # blank means "use the default"
                problem = (service.validate_range(g.db, tid, value) if spec.kind == "range"
                           else service.validate(spec.code, value))
                if problem:
                    errors.append(problem)
                else:
                    values[spec.code] = value
            if errors:
                if autosave:
                    return jsonify(saved=False, message="Not saved: " + "; ".join(errors))
                for e in errors:
                    flash(e, "error")
            else:
                for code in ELSEWHERE:
                    # Kept even when empty: broad campaigns ([]) is a setting.
                    if code in current:
                        values[code] = current[code]
                # A ticked "keep" records last month's setting as this month's
                # decision - it runs the same either way, but it counts.
                for spec in specs:
                    if (keeps and spec.code not in values and spec.code in standing
                            and request.form.get(f"keep_{spec.code}")):
                        values[spec.code] = standing[spec.code]
                # Spending never runs past the cash: stock, marketing and the
                # other budgets must fit cash plus the loan applied for.
                bal, refusal = _cash_check(rnd, tid, values, standing, specs)
                if refusal:
                    db.save_draft(g.db, rnd, tid, values, refusal)
                    if autosave:
                        return jsonify(saved=False, draft=True,
                                       message="Your changes are kept but not submitted: "
                                               + refusal)
                    flash(refusal, "error")
                    current = values        # show what they typed, not saved
                else:
                    db.submit(g.db, rnd, tid, values, session["user"])
                    db.clear_draft(g.db, rnd, tid)
                    note = service.auto_order_note(bal)
                    if autosave:
                        # One line in the activity log per stretch of editing.
                        if not db.logged_lately(g.db, session["user"], "autosave", 10):
                            with g.db:
                                db.log(g.db, session["user"], "autosave",
                                       f"r{rnd}: {len(values)} decisions")
                        return jsonify(saved=True, note=note)
                    with g.db:
                        db.log(g.db, session["user"], "submit",
                               f"r{rnd}: {len(values)} decisions")
                    flash(f"Submitted for round {rnd}. You may revise until the "
                          f"instructor closes it.", "ok")
                    if note:
                        flash(note, "error")
                    return redirect(url_for("home"))

        by_group: dict[str, list] = {}
        for spec in specs:
            by_group.setdefault(spec.group, []).append(spec)

        shelf = service.monthly_catalogue(g.db, tid, current)
        summaries = {
            s.code: service.decision_summary(s, current.get(s.code),
                                             catalogues.get(s.code))
            for s in specs
        }
        counted = [s for s in specs if s.code != "12.5"]   # the memo has its own marks
        taken = sum(1 for s in counted if s.code in current)
        kept = {s.code: service.decision_summary(s, standing[s.code], catalogues.get(s.code))
                for s in specs if s.code in standing}
        return render_template(
            "submit.html", round=rnd, by_group=by_group,
            current=current, previous=previous, catalogues=catalogues,
            default_shares={s.code: service.default_shares(params, s.catalogue)
                            for s in specs if s.kind == "shares"},
            # What "leave it" means, named: last month's setting under rules
            # v2, the default before.
            standing={s.code: service.standing_choice(
                          s, standing if keeps else {}, catalogues.get(s.code, []))
                      for s in specs if s.kind == "select"},
            carried=standing,
            shelf=shelf, summaries=summaries, taken=taken,
            counted=len(counted),
            loan=service.loan_advice(g.db, tid, rnd, current, standing),
            ai_status=service.ai_status(g.db, tid),
            pending=pending,
            cash=service.cash_balance(g.db, tid, rnd, current, standing),
            keeps=keeps, kept=kept,
            campaigns_open=any(s.code == targeting.DECISION for s in specs),
            standing_campaigns=(
                "carried forward: " + (service.campaign_summary(
                    service.standing_campaigns(g.db, tid, rnd - 1)) or "")
                if service.standing_campaigns(g.db, tid, rnd - 1) is not None
                else ""),
            totals=service.shelf_totals(shelf),
            bundles=service.bundle_rows(g.db, tid, current),
            range_change=(service.range_rows(g.db, tid, current)
                          if any(s.kind == "range" for s in specs) else None),
            purchase=(service.purchase_rows(g.db, tid, current, standing)
                      if any(s.code in (service.PURCHASE, "7.6") for s in specs) else None),
            previous_purchase=(service.decision_summary(
                REGISTRY[service.PURCHASE], previous.get(service.PURCHASE))
                if service.PURCHASE in previous else ""),
            handbook={s.code: service.handbook_entry(s) for s in specs},
            range_changes="1.3" in {s.code for s in specs},
            funnel=service.funnel_now(g.db, tid),
            handbook_url=url_for("handbook"),
            group_order=sorted(by_group, key=lambda gr: int(gr[1:])))

    # Teams do not download their workbook for now: the instructor reviews it
    # first, from the console. ECOMSIM_TEAM_WORKBOOKS=1 opens it to teams.
    team_workbooks = os.environ.get("ECOMSIM_TEAM_WORKBOOKS") == "1"
    app.config["TEAM_WORKBOOKS"] = team_workbooks

    @app.route("/results/<int:round_>")
    @login_required("team")
    def results(round_):
        html = service.team_report(
            g.db, session["team_id"], round_,
            download=url_for("results_xlsx", round_=round_)
            if _team_workbook_ok(round_) else None,
            month_url=lambda m: url_for("results", round_=m))
        if html is None:
            abort(404)
        return Response(html, mimetype="text/html")

    @app.route("/results/<int:round_>.xlsx")
    @login_required("team")
    def results_xlsx(round_):
        if not _team_workbook_ok(round_):
            abort(404)
        return _workbook(session["team_id"], round_, for_team=True)

    def _team_workbook_ok(round_: int) -> bool:
        """Teams get a month's workbook once the instructor ticks it for that
        month (or ECOMSIM_TEAM_WORKBOOKS=1 opens every month)."""
        return app.config["TEAM_WORKBOOKS"] or db.workbook_open(g.db, round_)

    @app.get("/rankings")
    @login_required("team")
    def rankings():
        """Every month's ranking up to the latest the instructor has published:
        the cumulative score as it stood, and the month on its own."""
        upto = db.rankings_published(g.db, db.game(g.db)["round"] or 0)
        if not upto:
            abort(404)
        months = service.rankings(g.db, upto)
        try:
            pick = int(request.args.get("month", upto))
        except ValueError:
            pick = upto
        shown = next((m for m in months if m["month"] == pick), months[-1])
        return render_template("rankings.html", months=months, shown=shown,
                               profit=db.profit_scoring(g.db),
                               me=session["team_id"])

    def _workbook(team_id, round_, for_team=False):
        made = service.team_workbook(g.db, team_id, round_, for_team=for_team)
        if made is None:
            abort(404)
        data, filename = made
        return Response(
            data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    # --- Instructor -----------------------------------------------------------

    @app.route("/admin")
    @login_required("admin")
    def admin():
        game = db.game(g.db)
        nxt = game["round"] + 1
        teams = db.accounts(g.db, "team")
        foundings = db.foundings(g.db) if game["start_mode"] == "founding" else {}
        return render_template(
            "admin.html", next_round=nxt,
            status=db.submission_status(g.db, game["open_round"] or nxt),
            drafts=db.drafts(g.db, game["open_round"] or nxt),
            teams=teams, audit=db.audit(g.db, 12),
            overrides=db.overrides(g.db),
            setting_up=(game["start_mode"] == "founding" and game["round"] == 0),
            foundings=foundings,
            off_range=service.off_range_stock(g.db),
            report_sections=db.SECTIONS, rankings_from=db.RANKINGS_FROM,
            report_months=list(range(1, game["total_rounds"] + 1)),
            report_view={m: db.report_view(g.db, m)
                         for m in range(1, game["total_rounds"] + 1)},
            fair_from=db.fair_pricing_from(g.db),
            loans_from=db.loans_from(g.db), costs_from=db.costs_from(g.db),
            affiliates_from=db.affiliates_from(g.db), returns_from=db.returns_from(g.db),
            pools_from=db.pools_from(g.db))

    @app.post("/admin/category-pools")
    @login_required("admin")
    def admin_category_pools():
        """Move a running game onto category demand pools from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_pools_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"Category demand pools from month {month}: each store competes only "
                  f"for the categories it sells. Months before it stay exactly as they "
                  f"were played. Tell the teams before they submit month {month}.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/supplier-returns")
    @login_required("admin")
    def admin_supplier_returns():
        """Let teams send stock back to the supplier (7.6) from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_returns_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"From month {month} teams can return stock to the supplier (7.6), "
                  f"which keeps half of its cost. Tell the teams before they submit "
                  f"month {month}.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/affiliates")
    @login_required("admin")
    def admin_affiliates():
        """Make affiliate commission (3.6) bring partner sales, and be paid only
        on them, in a running game from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_affiliates_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"From month {month} affiliates bring their own sales and commission is "
                  f"paid only on those. Tell the teams before they submit month {month}.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/costs")
    @login_required("admin")
    def admin_costs():
        """Charge packaging, 3PL and quality positioning their full cost in a
        running game from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_costs_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"From month {month} packaging, 3PL and quality positioning carry their "
                  f"full cost. Tell the teams before they submit month {month}.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/loans")
    @login_required("admin")
    def admin_loans():
        """Move a running game onto loans-as-a-decision from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_loans_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"From month {month} teams approve their own working capital loan, "
                  f"and spare cash repays it. Tell the teams before they submit "
                  f"month {month}: an unapproved month has its stock order cut.", "ok")
        return redirect(url_for("admin"))

    @app.get("/admin/preview")
    @login_required("admin")
    def admin_preview():
        """The next month's console, run on a copy: nothing is saved."""
        game = db.game(g.db)
        if game["round"] >= game["total_rounds"]:
            abort(404)
        try:
            made = service.preview_round(g.db, memo_url=lambda team, rnd: url_for(
                "admin_memo", round_=rnd, team=team, back="preview"))
        except BandViolation as exc:
            flash(f"Cannot preview: {exc}", "error")
            return redirect(url_for("admin"))
        if made is None or made[1] is None:
            abort(404)
        month, html = made
        banner = (
            '<div style="position:sticky;top:0;z-index:99;background:#fab219;color:#111;'
            'padding:10px 16px;font:600 14px Inter,sans-serif">'
            f'Preview of month {month} &middot; nothing has been saved. This is what '
            f'Run would produce with the decisions submitted so far; teams see nothing. '
            f'Memo verdicts you give here are kept and count when the month runs. '
            f'<a href="{url_for("admin")}" style="color:#111">Back to the console</a></div>')
        html = html.replace("<body>", "<body>" + banner, 1) if "<body>" in html \
            else banner + html
        return Response(html, mimetype="text/html")

    @app.post("/admin/pricing")
    @login_required("admin")
    def admin_pricing():
        """Move a running game onto like-for-like pricing from a later month."""
        try:
            month = int(request.form.get("month", ""))
            db.set_fair_pricing_from(g.db, month, session["user"])
        except ValueError as exc:
            flash(f"Not changed: {exc}.", "error")
        else:
            flash(f"Like-for-like pricing from month {month}. Months before it "
                  f"stay exactly as they were played. Tell the teams before "
                  f"they submit month {month}.", "ok")
        return redirect(url_for("admin"))

    @app.get("/admin/playbook")
    @login_required("admin")
    def admin_playbook():
        """The scoring playbook: each pillar's measures, the decisions that
        move them and where teams lose the points - for coaching."""
        return render_template("admin_playbook.html", ops=service.operations_guide(g.db),
                               cust=service.customer_guide(g.db),
                               pillars=service.pillar_guide(g.db),
                               profit=db.profit_scoring(g.db))

    @app.route("/admin/strategy")
    @login_required("admin")
    def admin_strategy():
        """Every team's choices side by side: options down, teams across."""
        game = db.game(g.db)
        # Narrow columns: the team number over its brand, the same two names
        # every page uses.
        brands = service.brands(g.db)
        heads = [{"team_id": a["team_id"], "name": naming.number(a["team_id"]),
                  "brand": brands.get(a["team_id"], ""),
                  "ai": _is_ai(a["display_name"]) or _is_ai(brands.get(a["team_id"]))}
                 for a in db.accounts(g.db, "team")]
        # An AI-run team is the benchmark, not one of the class: it goes last.
        heads.sort(key=lambda h: h["ai"])
        teams = [h["team_id"] for h in heads]
        last = game["open_round"] or game["round"]
        try:
            month = int(request.args.get("month", last))
        except ValueError:
            month = last
        month = max(0, min(month, game["total_rounds"]))
        founding_groups = (compare.founding_blocks(g.db, teams, {
            "tier": TIER_CHOICES, "model": MODEL_CHOICES,
            "sourcing": SOURCING_CHOICES, "tech_stack": STACK_CHOICES,
            "fulfilment": FULFILMENT_CHOICES, "gateway": GATEWAY_CHOICES})
            if game["start_mode"] == "founding" else [])
        return render_template(
            "admin_strategy.html", heads=heads, month=month, last=last,
            founding_groups=founding_groups,
            month_groups=compare.month_blocks(g.db, teams, month) if month else [],
            range_rows=_changed_range(teams, month), stock=_changed_stock(teams, month))

    def _changed_range(teams, month):
        """Prices and discounts this month, each marked with its change on last month."""
        if not month:
            return []
        rows = compare.range_table(g.db, teams, month)
        if month > 1:
            compare.with_change(rows, compare.range_table(g.db, teams, month - 1),
                                ("price", "discount"), points=("discount",))
        return rows

    def _changed_stock(teams, month):
        """Stock, cover and orders this month, each marked with its change on last month."""
        if not month:
            return {"rows": [], "ran": False}
        stock = compare.stock_table(g.db, teams, month)
        if month > 1:
            compare.with_change(stock["rows"], compare.stock_table(g.db, teams, month - 1)["rows"],
                                ("stock", "cover", "ordered"))
        return stock

    @app.post("/admin/report-view")
    @login_required("admin")
    def admin_report_view():
        """Which sections each month's team report shows: one tick per section
        per month, saved for every month on the page."""
        ticked = set(request.form.getlist("show"))
        try:
            months = [int(m) for m in request.form.get("months", "").split(",") if m]
        except ValueError:
            months = []
        changed = []
        for m in months:
            want = {key: f"{key}:{m}" in ticked for key, _ in db.SECTIONS}
            if want != db.report_view(g.db, m):
                db.set_report_view(g.db, m, want, session["user"])
                changed.append(m)
        flash("Saved: " + (", ".join(f"month {m}" for m in changed) + " updated."
                           if changed else "nothing changed."), "ok")
        return redirect(url_for("admin") + "#report-view")

    @app.post("/admin/open")
    @login_required("admin")
    def admin_open():
        rnd = int(request.form.get("round", 0)) or None
        db.set_game(g.db, open_round=rnd)
        with g.db:
            db.log(g.db, session["user"], "round.open",
                   f"r{rnd}" if rnd else "closed")
        flash(f"Round {rnd} open for submissions." if rnd
              else "Submissions closed.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/run")
    @login_required("admin")
    def admin_run():
        try:
            result = service.process_round(g.db, session["user"])
        except BandViolation as exc:
            flash(f"Refused: {exc}", "error")
            return redirect(url_for("admin_params"))
        flash(f"Round {result['round']} processed "
              f"({result['submitted']} of {result['teams']} teams submitted; "
              f"the rest kept their previous decisions).", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/returns")
    @login_required("admin")
    def admin_returns():
        """Return every team's off-range stock to the supplier, refunded in
        full, when the next month runs. Cancel undoes it until then."""
        if request.form.get("cancel"):
            nxt = db.game(g.db)["round"] + 1
            db.cancel_returns(g.db, nxt, service.OFF_RANGE, session["user"])
            flash(f"Stock returns for month {nxt} cancelled.", "ok")
            return redirect(url_for("admin"))
        held = service.schedule_off_range_returns(g.db, session["user"])
        if not held["teams"]:
            flash("No team holds stock outside its range.", "error")
        else:
            flash(f"Scheduled: {sum(t['units'] for t in held['teams']):,.0f} units go back "
                  f"to the supplier when month {held['round']} runs, refunded "
                  f"PKR {sum(t['refund'] for t in held['teams']):,.0f} in total.", "ok")
        return redirect(url_for("admin"))

    @app.post("/admin/rollback")
    @login_required("admin")
    def admin_rollback():
        # Only a round that has actually run can be undone. A blank field used
        # to crash the page, and a round at or past the current one was
        # reported as a successful rollback while nothing changed.
        now = db.game(g.db)["round"]
        try:
            to = int(request.form.get("to_round", ""))
        except ValueError:
            to = -1
        if not 0 <= to < now:
            flash("Nothing to roll back yet - no round has been run."
                  if now == 0 else
                  f"Pick a round to go back to, from 0 to {now - 1}.", "error")
            return redirect(url_for("admin"))

        db.rollback(g.db, to, session["user"])
        undone = (f"Round {now} undone" if to == now - 1
                  else f"Rounds {to + 1} to {now} undone")
        flash(f"{undone}; the game is back at the end of round {to}. "
              f"Submissions are kept and now closed: fix a parameter and run "
              f"round {to + 1} again, or open it if a team needs to change "
              f"its decisions first.", "ok")
        return redirect(url_for("admin"))

    @app.route("/admin/decisions", methods=["GET", "POST"])
    @login_required("admin")
    def admin_decisions():
        game = db.game(g.db)
        rnd = int(request.args.get("round", game["round"] + 1))
        if request.method == "POST":
            rnd = int(request.form["round"])
            chosen = set(request.form.getlist("open"))
            for code in REGISTRY:
                db.set_window(g.db, code, rnd, code in chosen, session["user"])
            flash(f"Round {rnd}: {len(chosen)} decisions open.", "ok")
            return redirect(url_for("admin_decisions", round=rnd))

        open_now = {s.code for s in service.open_decisions(g.db, rnd)}
        by_group: dict[str, list] = {}
        for code, spec in REGISTRY.items():
            if code in cod.DECISIONS and not db.cod_rules(g.db):
                continue
            by_group.setdefault(spec.group, []).append(spec)
        return render_template("admin_decisions.html", round=rnd,
                               by_group=by_group, open_now=open_now)

    @app.route("/admin/params", methods=["GET", "POST"])
    @login_required("admin")
    def admin_params():
        params = service.load_params(g.db)
        if request.method == "POST":
            new = {}
            for name in params.specs:
                raw = request.form.get(name, "").strip()
                if raw:
                    new[name] = float(raw)
            try:
                service.P.load(new)            # band check before saving
            except BandViolation as exc:
                flash(f"Refused: {exc}", "error")
                return redirect(url_for("admin_params"))
            db.set_overrides(g.db, new, session["user"])
            flash("Saved. Changing economics mid-game affects future rounds only.",
                  "ok")
            return redirect(url_for("admin_params"))

        return render_template("admin_params.html", params=params,
                               overrides=db.overrides(g.db),
                               warnings=params.warnings)

    @app.get("/favicon.ico")
    def favicon():
        """Browsers ask for this path whatever the page links to."""
        return app.send_static_file("favicon.ico")

    @app.get("/healthz")
    def healthz():
        """Liveness probe for the host. Confirms the database answers."""
        try:
            db.game(g.db)
        except Exception:
            return Response("unhealthy", status=503, mimetype="text/plain")
        return Response("ok", mimetype="text/plain")

    @app.post("/admin/teams/clear-initial")
    @login_required("admin")
    def admin_clear_initial():
        n = db.clear_initial_passwords(g.db, session["user"])
        flash(f"Cleared {n} initial passwords. They cannot be shown again.", "ok")
        return redirect(url_for("admin_teams"))

    @app.route("/admin/teams", methods=["GET", "POST"])
    @login_required("admin")
    def admin_teams():
        game = db.game(g.db)
        # The world is built once, on the first run, and sized then. Adding a
        # seat afterwards would hand a team a company the market has never
        # heard of, so the roster is fixed the moment trading starts.
        locked = game["round"] > 0

        if request.method == "POST":
            action = request.form.get("action", "password")
            if action != "password" and locked:
                flash("Trading has started. The roster is fixed from month 1.",
                      "error")
            elif action == "add":
                count = max(1, min(12, int(request.form.get("count", 1) or 1)))
                db.add_teams(g.db, count, session["user"])
                flash(f"Added {count} team{'' if count == 1 else 's'}. "
                      f"Their passwords are listed below.", "ok")
            elif action == "remove":
                tid = request.form.get("team_id", "")
                if len(db.accounts(g.db, "team")) <= 2:
                    flash("A market needs at least two teams.", "error")
                else:
                    db.remove_team(g.db, tid, session["user"])
                    flash(f"{tid} removed, with its setup and submissions.", "ok")
            elif action == "field":
                db.set_game(
                    g.db,
                    ai_competitors=max(0, min(8, int(
                        request.form.get("ai_competitors", 2) or 0))),
                    ai_aggression=max(0.0, min(1.0, float(
                        request.form.get("ai_aggression", 0.5) or 0.5))))
                flash("Field updated.", "ok")
            else:
                username = request.form["username"]
                password = request.form["password"].strip()
                if len(password) < 6:
                    flash("Password must be at least 6 characters.", "error")
                else:
                    db.set_password(g.db, username, password, session["user"])
                    flash(f"Password for {username} changed.", "ok")
            return redirect(url_for("admin_teams"))

        return render_template(
            "admin_teams.html", teams=db.accounts(g.db), locked=locked,
            team_count=len(db.accounts(g.db, "team")))

    @app.post("/theme")
    @login_required()
    def set_theme():
        """Appearance, remembered against the account."""
        choice = (request.form.get("theme") or "").strip()
        if choice in db.THEMES:
            db.set_theme(g.db, session["user"], choice)
            session["theme"] = choice
        home = url_for("home") if session.get("role") == "team" \
            else url_for("admin")
        return redirect(safe_next(app, request.form.get("next"),
                                  session.get("role")) or home)

    @app.post("/setup")
    @login_required("team")
    def setup():
        """A team names its company and its brand, and states its remit.

        The team itself is its number: every page names it "Team 3 · <brand>"
        (ecomsim.naming), so there is no free-text team name to set.
        """
        tid = session["team_id"]
        fields = {
            "company_name": (request.form.get("company_name") or "").strip()[:60],
            "brand_name": (request.form.get("brand_name") or "").strip()[:60],
            "objective": (request.form.get("objective") or "").strip(),
        }
        if fields["objective"] not in founding.OBJECTIVE_LABELS:
            fields["objective"] = ""
        choice = (request.form.get("theme") or "").strip()
        if choice in db.THEMES:
            db.set_theme(g.db, session["user"], choice)
            session["theme"] = choice
        if any(fields.values()):
            db.set_identity(g.db, tid, fields, session["user"])
        flash("Saved." if any(fields.values()) else "Nothing to change.",
              "ok" if any(fields.values()) else "error")
        return redirect(url_for("brief"))

    @app.route("/admin/report/<team>/<int:round_>")
    @login_required("admin")
    def results_admin(team, round_):
        html = service.team_report(g.db, team, round_,
                                   download=url_for("results_admin_xlsx", team=team, round_=round_),
                                   month_url=lambda m: url_for("results_admin", team=team, round_=m),
                                   instructor=True)
        if html is None:
            abort(404)
        return Response(html, mimetype="text/html")

    @app.route("/admin/report/<team>/<int:round_>.xlsx")
    @login_required("admin")
    def results_admin_xlsx(team, round_):
        return _workbook(team, round_)

    @app.route("/admin/console/<int:round_>")
    @login_required("admin")
    def admin_console(round_):
        html = service.instructor_console(
            g.db, round_,
            workbook_url=lambda team: url_for("results_admin_xlsx", team=team, round_=round_),
            workbooks_zip=url_for("admin_workbooks", round_=round_),
            memo_url=lambda team, rnd: url_for("admin_memo", round_=rnd, team=team),
            console_url=lambda r: url_for("admin_console", round_=r),
            allocation_url=url_for("admin_allocation", round_=round_))
        if html is None:
            abort(404)
        return Response(html, mimetype="text/html")

    @app.route("/admin/allocation/<int:round_>.xlsx")
    @login_required("admin")
    def admin_allocation(round_):
        """How the market's orders were shared, months 1 to round_, rebuilt
        from the saved game: market, segments, each team's factors and orders."""
        made = service.allocation_workbook(g.db, round_)
        if made is None:
            abort(404)
        data, filename = made
        return Response(
            data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.post("/admin/memo/<int:round_>/<team>")
    @login_required("admin")
    def admin_memo(round_, team):
        """The instructor's verdict on a team's memo: does it match the month?"""
        db.set_memo_review(g.db, round_, team, request.form.get("ok") == "1",
                           session["user"])
        if request.args.get("back") == "preview":     # judged before the month ran
            return redirect(url_for("admin_preview") + f"#{team}")
        return redirect(url_for("admin_console", round_=round_) + f"#{team}")

    @app.route("/admin/workbooks/<int:round_>.zip")
    @login_required("admin")
    def admin_workbooks(round_):
        data = service.all_workbooks(g.db, round_)
        if data is None:
            abort(404)
        return Response(data, mimetype="application/zip", headers={
            "Content-Disposition": f'attachment; filename="results_workbooks_month_{round_}.zip"'})

    @app.route("/admin/export/<int:round_>.csv")
    @login_required("admin")
    def admin_export(round_):
        """The escape hatch. If this app fails mid-class, download and run
        `py run.py round --decisions <file>` offline."""
        return Response(
            service.export_decisions(g.db, round_), mimetype="text/csv",
            headers={"Content-Disposition":
                     f"attachment; filename=decisions_r{round_}.csv"})

    # --- Past games -----------------------------------------------------------

    @app.route("/admin/games")
    @login_required("admin")
    def admin_games():
        return render_template(
            "admin_games.html",
            past=db.archives(app.config["DATABASE"]),
            teams=len(db.accounts(g.db, "team")))

    @app.post("/admin/games/new")
    @login_required("admin")
    def admin_new_game():
        current = db.game(g.db)
        name = (request.form.get("name") or "").strip()[:80]
        try:
            teams = int(request.form.get("teams", 0))
            rounds = int(request.form.get("rounds", 0))
        except ValueError:
            teams = rounds = 0
        start_mode = request.form.get("start_mode", "founding")
        problem = (
            "Type NEW GAME to confirm." if
            (request.form.get("confirm") or "").strip().upper() != "NEW GAME"
            else "Give the new game a name." if not name
            else "Between 2 and 20 teams." if not 2 <= teams <= 20
            else "Between 1 and 24 rounds." if not 1 <= rounds <= 24
            else "Pick how teams start." if start_mode not in
            ("founding", "going_concern") else None)
        if problem:
            flash(f"No new game started. {problem}", "error")
            return redirect(url_for("admin_games"))

        saved, _ = db.new_game(
            g.db, app.config["DATABASE"], name=name, teams=teams,
            rounds=rounds, start_mode=start_mode,
            keep_overrides=bool(request.form.get("keep_overrides")),
            actor=session["user"])
        # Keep the instructor who did it signed in; everyone else is out.
        session["epoch"] = db.game(g.db)["epoch"]
        flash(f"'{current['name']}' is saved under Past games. '{name}' has "
              f"started with {teams} new teams - collect their passwords "
              f"below.", "ok")
        return redirect(url_for("admin_teams"))

    def _past(archive_id: str):
        path = db.find_archive(app.config["DATABASE"], archive_id)
        if path is None:
            abort(404)
        # Closed with the live connection at the end of the request.
        g.past_db = con = db.connect_archive(path)
        return path, con

    @app.route("/admin/games/<archive_id>")
    @login_required("admin")
    def admin_past_game(archive_id):
        path, con = _past(archive_id)
        past = db.game(con)
        return render_template(
            "admin_past_game.html", archive_id=archive_id, past=past,
            table=service.final_table(con),
            teams=db.accounts(con, "team"),
            past_names=service.team_labels(con),
            audit=db.audit(con, 200),
            size=path.stat().st_size)

    def _rerun(con):
        """The game played again on the category rules (web/rerun.py). It
        reads the game and never writes to it."""
        from . import rerun
        made = rerun.workbook(con)
        if made is None:
            abort(404)
        data, filename = made
        return Response(
            data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.route("/admin/rerun.xlsx")
    @login_required("admin")
    def admin_rerun():
        return _rerun(g.db)

    @app.route("/admin/games/<archive_id>/rerun.xlsx")
    @login_required("admin")
    def admin_past_rerun(archive_id):
        return _rerun(_past(archive_id)[1])

    @app.route("/admin/games/<archive_id>/download")
    @login_required("admin")
    def admin_past_download(archive_id):
        path = db.find_archive(app.config["DATABASE"], archive_id)
        if path is None:
            abort(404)
        return send_file(path, as_attachment=True,
                         download_name=f"{archive_id}.db",
                         mimetype="application/vnd.sqlite3")

    @app.route("/admin/games/<archive_id>/console/<int:round_>")
    @login_required("admin")
    def admin_past_console(archive_id, round_):
        _, con = _past(archive_id)
        html = service.instructor_console(
            con, round_,
            console_url=lambda r: url_for("admin_past_console", archive_id=archive_id,
                                          round_=r))
        if html is None:
            abort(404)
        return Response(html, mimetype="text/html")

    @app.route("/admin/games/<archive_id>/report/<team>/<int:round_>")
    @login_required("admin")
    def admin_past_report(archive_id, team, round_):
        _, con = _past(archive_id)
        html = service.team_report(
            con, team, round_, instructor=True,
            month_url=lambda m: url_for("admin_past_report", archive_id=archive_id,
                                        team=team, round_=m))
        if html is None:
            abort(404)
        return Response(html, mimetype="text/html")

    @app.route("/admin/games/<archive_id>/export/<int:round_>.csv")
    @login_required("admin")
    def admin_past_export(archive_id, round_):
        _, con = _past(archive_id)
        return Response(
            service.export_decisions(con, round_), mimetype="text/csv",
            headers={"Content-Disposition":
                     f"attachment; filename={archive_id}_decisions_r{round_}.csv"})
