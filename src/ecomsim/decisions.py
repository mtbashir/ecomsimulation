"""Decision registry and resolution.

The rule that makes presets work (docs/04-configurability.md):

    The engine never reads a decision directly. It reads a resolved value -
    the team's input if the decision is enabled and unlocked, otherwise the
    configured default.

Disabling a decision removes student agency over it. It never removes it from
the model, which is why Foundation running on a full-depth engine is a better
product than Foundation on a Foundation engine.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

PRESETS = {
    "foundation": 24,
    "standard": 38,
    "advanced": 56,
    "expert": 92,
}


@dataclass(frozen=True)
class DecisionSpec:
    """One lever, described well enough that a student needs no glossary.

    ``name``, ``help`` and ``options`` are the entire user interface. A team
    reading the form should understand what the lever does and what moves when
    they pull it, without cross-referencing the handbook or memorising a code.
    """
    code: str
    group: str
    name: str
    kind: str          # select | multi | shares | num | pct | curr | per_sku | text | campaigns | range
    default_when_disabled: object
    presets: frozenset[str]  # presets in which this decision is enabled
    unlock_round: int = 1
    min_granularity: int = 1  # max ROUND_MONTHS at which it stays an action
    help: str = ""            # what it does and what it trades off, in one line
    unit: str = ""            # shown next to the input: PKR, %, units, weeks
    guide: str = ""           # a typical range, so a blank field is not a guess
    options: tuple = ()       # ((value, label, note), ...) for a select
    catalogue: str = ""       # skus | studies | couriers | suppliers - option source
    # Which business function the lever belongs to, and how deep it goes:
    # 1 core (the headline lever of the function), 2 detailed, 3 specialist.
    # Modules (ecomsim.modules) choose decisions by function and depth.
    function: str = ""
    depth: int = 2


# Every preset. Most levers are on from Foundation upward; the ones that are
# not name their presets explicitly.
ALL = frozenset({"foundation", "standard", "advanced", "expert"})


# The registry as built. docs/01-decision-list.md carries it as a table written
# by tools/doc_tables.py (tests/test_docs.py fails when they disagree), with
# the original 56-field design beside it.
#
# Every row carries its own help text. The form is generated from this table,
# so a lever that reads badly on screen is fixed here, once, and not in a
# template.
REGISTRY: dict[str, DecisionSpec] = {
    d.code: d for d in [

        # --- Assortment & product -------------------------------------------
        DecisionSpec(
            "1.1", "G1", "Range, prices and sourcing", "grid", None, ALL,
            help="What you charge for each product, and where each one is "
                 "sourced from. Cost follows the sourcing choice, so the margin "
                 "on every line moves with it. This grid is price and sourcing "
                 "only.",
            catalogue="skus"),
        DecisionSpec(
            "1.5", "G1", "Product quality positioning", "select", None, ALL,
            help="Where your catalogue sits on quality. A higher tier lifts "
                 "how customers rate you and converts better, but costs more "
                 "to source. Leave on automatic and your actual product mix "
                 "decides it for you.",
            options=(
                ("", "Automatic - follow my product mix",
                 "Quality comes from what you actually sell"),
                ("economy", "Economy", "Cheapest to source, weakest perception"),
                ("standard", "Standard", "The middle of the market"),
                ("premium", "Premium", "Best perceived quality, highest cost"),
            )),
        DecisionSpec(
            "1.2", "G1", "Bundles", "bundles", [],
            frozenset({"standard", "advanced", "expert"}),
            help="Three-packs of your own products, priced as a pack. Offering "
                 "bundles lifts average order value; the pack price decides how "
                 "many customers take it, and only your three most attractive "
                 "packs count. The saving is the reason to buy: with none few "
                 "take it, priced above three singles nobody does, and a deep "
                 "saving gives margin away on units most buyers would have "
                 "bought anyway.",
            catalogue="skus"),

        DecisionSpec(
            "1.3", "G1", "Range changes", "range", None,
            frozenset({"standard", "advanced", "expert"}), unlock_round=3,
            help="Add a product to your range, or drop one. An added product is "
                 "ordered now - a month of expected sales, on normal supplier "
                 "terms - and goes on sale when that stock lands. A dropped "
                 "product stops selling at once; its stock goes back to the "
                 "supplier for a refund, less a restocking fee. Your range stays "
                 "between 12 and 18 products.",
            catalogue="skus"),

        # --- Pricing ---------------------------------------------------------
        DecisionSpec(
            "2.2", "G2", "Site-wide discount", "pct", 0.0, ALL,
            unit="%",
            help="Average discount off list price across the whole site. "
                 "Every point you give away buys volume and costs margin.",
            guide="Typical 0-25%. Above 30% and you are buying revenue you "
                  "cannot afford."),
        DecisionSpec(
            "2.4", "G2", "Free-delivery order threshold", "curr", 2500, ALL,
            unit="PKR",
            help="Cart value above which the customer pays no delivery fee. "
                 "Set a little above a typical basket and customers add items "
                 "to reach it; set far above and small buyers walk away. Free "
                 "delivery on everything wins orders but gives no one a reason "
                 "to add items.",
            guide="Typical PKR 1,500-3,500; compare it with your own average "
                  "order. Enter 0 for free delivery on everything."),

        # --- Marketing -------------------------------------------------------
        DecisionSpec(
            "3.1", "G3", "Meta ads (Facebook & Instagram)", "curr", 468_000, ALL,
            unit="PKR this month",
            help="Your volume channel: mid intent, mid cost, the largest "
                 "audience. Most of your new customers come from here.",
            guide="Typical PKR 300,000-700,000"),
        DecisionSpec(
            "3.2", "G3", "Google Search ads", "curr", 234_000, ALL,
            unit="PKR this month",
            help="The highest-intent traffic you can buy - people already "
                 "looking for what you sell - but the audience runs out, so "
                 "returns fall away fast above a point.",
            guide="Typical PKR 150,000-350,000"),
        DecisionSpec(
            "3.4", "G3", "TikTok ads", "curr", 168_000, ALL,
            unit="PKR this month",
            help="Cheap reach on a younger audience. Volume is there but "
                 "intent is low, so it leans hard on good creative.",
            guide="Typical PKR 80,000-300,000"),
        DecisionSpec(
            "3.8", "G3", "Creative production budget", "curr", 200_000,
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            unit="PKR this month",
            help="Shoots, video and copywriting. Does not buy traffic itself - "
                 "it raises the return on every rupee of paid media you do "
                 "spend, and decays if you stop.",
            guide="Typical PKR 100,000-350,000"),
        DecisionSpec(
            "3.9", "G3", "Brand-building spend", "curr", 267_000,
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            unit="PKR this month",
            help="Awareness advertising. It builds your brand, which brings "
                 "visits you do not pay for. Slow to pay back: most of the "
                 "effect lands one to two months later, and it fades if you stop.",
            guide="Typical PKR 150,000-400,000"),
        DecisionSpec(
            "3.10", "G3", "Campaign setup", "campaigns", [],
            frozenset({"standard", "advanced", "expert"}), unlock_round=3,
            help="How your Meta, TikTok and Google budgets are spent: which "
                 "products each campaign promotes, and to whom - age, gender, "
                 "cities, interests, language and format. The budgets stay "
                 "what they are; the right audience makes each rupee buy more "
                 "visits that order, the wrong one buys clicks that do not. "
                 "A campaign that names products also sells more of them - "
                 "and needs the stock to match."),
        DecisionSpec(
            "3.6", "G3", "Affiliate & influencer commission", "pct", 0.0,
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            unit="% of revenue they refer",
            help="What you pay partners on the sales they bring you. A higher "
                 "rate gets partners to send more visitors, with diminishing "
                 "returns; some would have come anyway, and their customers leave "
                 "faster. Costs nothing when nothing sells, but a high rate eats "
                 "the margin on every referred order.",
            guide="Typical 5-12%"),

        # --- Channel ---------------------------------------------------------
        DecisionSpec(
            "4.1", "G4", "Sell on the marketplace (Daraz)", "select", "off",
            frozenset({"standard", "advanced", "expert"}), unlock_round=5,
            help="Listing on the marketplace puts you in front of shoppers who "
                 "would never find your site - but the marketplace takes a "
                 "commission on those orders and owns the customer.",
            options=(("off", "No - own site only", ""),
                     ("on", "Yes - list on the marketplace",
                      "Commission charged on marketplace orders"))),

        # --- Site & experience -----------------------------------------------
        DecisionSpec(
            "5.1", "G5", "Website experience investment", "curr", 0,
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            unit="PKR this month",
            help="Site speed, search, product pages and checkout. Raises "
                 "conversion on the traffic you already pay for, but the "
                 "improvement lands a month after you spend.",
            guide="Typical PKR 0-400,000"),

        # --- CRM & retention ---------------------------------------------------
        DecisionSpec(
            "6.1", "G6", "CRM & retention budget", "curr", 60_000, ALL,
            unit="PKR this month",
            help="SMS, WhatsApp, email and loyalty aimed at customers you "
                 "already have. Cuts churn and lifts repeat rate - the "
                 "cheapest growth available to you.",
            guide="Typical PKR 50,000-250,000"),

        # --- Supply & procurement ----------------------------------------------
        DecisionSpec(
            "7.2", "G7", "Supplier", "select", "B", ALL,
            help="Who makes your stock. The trade-off is cost against lead "
                 "time and minimum order size - cheap stock ties up cash and "
                 "arrives late.",
            catalogue="suppliers"),
        DecisionSpec(
            "7.1", "G7", "Stock to purchase this month", "num", None,
            frozenset({"standard", "advanced", "expert"}),
            unit="units",
            help="How many units to buy in - as a total, or product by product. "
                 "Too little and you stock out in a good month; too much and your "
                 "cash sits in a warehouse. Leave blank and the system orders to "
                 "your cover target.",
            guide="Leave blank to order automatically"),
        DecisionSpec(
            "7.5", "G7", "Safety stock cover", "num", 3, ALL,
            unit="weeks of demand",
            help="The buffer you hold on top of forecast demand. More cover "
                 "means fewer stock-outs and more cash tied up in inventory.",
            guide="Typical 2-6 weeks"),
        DecisionSpec(
            "7.6", "G7", "Return stock to supplier", "num", None,
            frozenset({"standard", "advanced", "expert"}),
            unit="units, product by product",
            help="Send stock you cannot sell back to the supplier. The supplier "
                 "keeps half of what it cost you as a restocking fee; the other "
                 "half comes back in cash this month.",
            guide="Optional - only for stock you hold"),
        DecisionSpec(
            "7.4", "G7", "Quality assurance spend", "curr", 80_000, ALL,
            unit="PKR this month",
            help="Inspection and testing before stock ships. Cuts defects, "
                 "returns and the bad reviews that follow them.",
            guide="Typical PKR 50,000-250,000"),

        # --- Fulfilment ---------------------------------------------------------
        DecisionSpec(
            "8.2", "G8", "Orders shipped through 3PL", "pct", 0.4, ALL,
            unit="% of orders",
            help="Share handled by an outsourced warehouse instead of your "
                 "own. Adds capacity with no capex, at a higher cost per order.",
            guide="Typical 20-60%"),
        DecisionSpec(
            "8.3", "G8", "Courier mix", "shares", None, ALL,
            unit="% of deliveries",
            help="How you split deliveries between couriers. Two things change "
                 "your results: what each costs per order, and how many parcels "
                 "it delivers. A failed delivery loses the sale and comes back "
                 "to you. Days and rural reach are for information only. "
                 "Shares must add up to 100%.",
            catalogue="couriers"),
        DecisionSpec(
            "8.5", "G8", "Packaging", "select", "basic", ALL,
            help="What the order looks like when it arrives. Better packaging "
                 "lifts your rating, and a better rating keeps more customers. "
                 "It costs more on every order you ship.",
            options=(("basic", "Basic", "Plain box, lowest cost per order"),
                     ("branded", "Branded", "Printed box, moderate cost"),
                     ("premium", "Premium unboxing",
                      "Best for your rating, highest cost"))),

        # --- Payments -------------------------------------------------------------
        DecisionSpec(
            "9.1", "G9", "Cash on delivery", "select", "on", ALL,
            help="How most Pakistani shoppers expect to pay. Without it, no "
                 "parcel is refused at the door. You are paid sooner. Fewer "
                 "visitors buy.",
            options=(("on", "Yes - accept cash on delivery",
                      "Most orders will be COD"),
                     ("off", "No - prepaid only",
                      "No refusals, somewhat fewer orders"))),
        DecisionSpec(
            "9.2", "G9", "Discount for paying online", "pct", 0.03,
            frozenset({"standard", "advanced", "expert"}),
            unit="%",
            help="A discount offered to customers who pay online instead of "
                 "cash on delivery. More customers pay in advance, so fewer "
                 "parcels are refused and you are paid sooner. You give up the "
                 "discount on every order paid online.",
            guide="Typical 2-8%"),
        DecisionSpec(
            "9.3", "G9", "Payment gateway", "select", "A", ALL,
            help="Who processes your online payments. A failed payment is a "
                 "lost order. All three charge the same fee, so the success "
                 "rate is the only difference.",
            options=(("A", "Gateway A - balanced", "91% of payments succeed"),
                     ("B", "Gateway B - least reliable", "84% of payments succeed"),
                     ("C", "Gateway C - most reliable",
                      "96% of payments succeed"))),
        # Checks before shipping, only in games on the cash-on-delivery rules (cod.py).
        DecisionSpec(
            "9.4", "G9", "Confirm cash-on-delivery orders", "select", "none",
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            help="Check with customers before you ship. Fewer parcels are refused "
                 "at the door. A few good orders are lost too. Calls add work for "
                 "your service team.",
            options=(("none", "No confirmation", "Every order ships"),
                     ("whatsapp", "WhatsApp message", "Cheap, stops some refusals"),
                     ("calls", "Phone call",
                      "Stops more refusals, needs more service staff"))),
        DecisionSpec(
            "9.5", "G9", "Advance payment on large orders", "select", "off",
            frozenset({"advanced", "expert"}), unlock_round=2,
            help="Ask customers to pay part of a large cash-on-delivery order "
                 "before you ship. Fewer large parcels are refused. Some good "
                 "customers leave, more of them if your rating is low. The advance "
                 "is refunded if the parcel is refused.",
            options=(("off", "No advance", "Customers pay the courier in full"),
                     ("on", "Ask for an advance",
                      "On orders above PKR 5,000, 20% first"))),

        # --- Customer service ---------------------------------------------------
        DecisionSpec(
            "10.1", "G10", "Customer service team size", "num", 4,
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            unit="people",
            help="Agents handling calls, chat and complaints. Too few and "
                 "response times slide, which shows up in churn and reviews "
                 "a month later.",
            guide="Typical 3-12 people"),
        DecisionSpec(
            "10.4", "G10", "Returns policy", "select", "customer_pays",
            frozenset({"standard", "advanced", "expert"}), unlock_round=2,
            help="Who pays when a customer sends something back. The more "
                 "generous the policy, the more parcels come back, and each one "
                 "adds a little work for your service team. It does not change "
                 "how many visitors buy.",
            options=(
                ("free", "Free returns", "Most returns"),
                ("customer_pays", "Customer pays return shipping",
                 "The market norm"),
                ("restocking", "Restocking fee charged",
                 "Fewest returns"))),

        DecisionSpec(
            "10.5", "G10", "How you run the business", "select", "standard",
            frozenset({"standard", "advanced", "expert"}),
            help="Your overheads: payroll and warehouse, and the service your "
                 "customers get for it. Match it to your price. A change starts "
                 "next month and costs PKR 400,000 to make.",
            options=(
                ("lean", "Lean", "45% lower payroll and warehouse, basic service"),
                ("standard", "Standard", "The usual cost, normal service"),
                ("full", "Full service", "35% higher payroll and warehouse, the best "
                 "service"))),

        # --- Technology & AI ------------------------------------------------------
        DecisionSpec(
            "11.1", "G11", "Product recommendation engine", "select", False,
            frozenset({"advanced", "expert"}), unlock_round=3,
            help="Personalised 'customers also bought'. Once it is live, orders "
                 "are worth about 7% more. It takes two months to build, and "
                 "may fail."),
        DecisionSpec(
            "11.2", "G11", "AI demand forecasting", "select", False,
            frozenset({"advanced", "expert"}), unlock_round=3,
            help="Cuts forecast error by about 40%, so you run out less and hold "
                 "less dead stock for the same cover. It takes two months to "
                 "build, and may fail."),
        DecisionSpec(
            # Withdrawn: enabled in no preset, so it is never on the form and
            # always resolves to No (see m04_capability.WITHDRAWN).
            "11.3", "G11", "Dynamic pricing", "select", False,
            frozenset(), unlock_round=3,
            help="Withdrawn from the game: it had no effect in the simulation. "
                 "Teams that paid for it are refunded."),
        DecisionSpec(
            "11.4", "G11", "AI customer service", "select", False,
            frozenset({"advanced", "expert"}), unlock_round=3,
            help="Automated first-line support. Each person on your service team "
                 "can answer 2.5 times as many contacts."),
        DecisionSpec(
            "11.5", "G11", "AI creative generation", "select", False,
            frozenset({"advanced", "expert"}), unlock_round=3,
            help="Machine-generated ad creative. It adds no creative quality of its "
                 "own. In a month you spend under PKR 300,000 on creative, it "
                 "holds your creative quality at 0.75 out of 1 or below."),

        # --- Finance & research ---------------------------------------------------
        DecisionSpec(
            "12.1", "G12", "Market research to buy", "multi", [], ALL,
            help="Research is not free and not perfect. Each study costs "
                 "money, carries a margin of error, and some arrive a month "
                 "late. Buy what will change a decision you are about to make.",
            catalogue="studies"),
        DecisionSpec(
            "12.5", "G12", "Board memo", "text", "", ALL,
            help="A short note on what you are trying to achieve this month "
                 "and why. Your instructor reads it; the model ignores it.",
            guide="Optional"),
        # Working capital: borrowing is a decision the team takes, not something
        # that happens to it (ecomsim.loans). Offered only in games that run on
        # the loan rules; a blank approval means no new borrowing this month.
        DecisionSpec(
            "12.6", "G12", "Working capital loan", "curr", None, ALL,
            help="How much the bank may lend you this month, at 22% a year, "
                 "charged only on what the month draws. Your stock, marketing "
                 "and other spending must fit your cash plus this loan: a month "
                 "that spends more cannot be submitted.",
            unit="PKR", guide="We suggest an amount from your own numbers"),
        DecisionSpec(
            "12.7", "G12", "Extra loan repayment", "curr", None, ALL,
            help="Pay back more than the automatic repayment. Spare cash above "
                 "a month of fixed costs repays the loan anyway; this pays down "
                 "more, saving interest at the cost of a thinner cushion.",
            unit="PKR", guide="Optional"),
    ]
}

# Business function and depth of every lever (docs/19-modules.md). Kept apart
# from the rows above so the help text stays readable; tests/test_modules.py
# fails if a decision is added without one.
FUNCTIONS = ("pricing", "range", "marketing", "channels", "supply", "fulfilment",
             "payments", "service", "technology", "finance", "governance")
TAGS: dict[str, tuple[str, int]] = {
    "1.1": ("pricing", 2), "2.2": ("pricing", 1), "1.2": ("pricing", 3), "2.4": ("pricing", 3),
    "1.5": ("range", 1), "1.3": ("range", 2),
    "3.1": ("marketing", 1), "3.2": ("marketing", 2), "3.4": ("marketing", 2),
    "6.1": ("marketing", 2), "3.8": ("marketing", 3), "3.9": ("marketing", 2),
    "3.10": ("marketing", 3), "3.6": ("marketing", 3),
    "4.1": ("channels", 1),
    "7.2": ("supply", 1), "7.1": ("supply", 2), "7.5": ("supply", 2), "7.6": ("supply", 3),
    "7.4": ("supply", 3),
    "8.2": ("fulfilment", 1), "8.3": ("fulfilment", 2), "8.5": ("fulfilment", 3),
    "9.1": ("payments", 1), "9.2": ("payments", 2), "9.3": ("payments", 2),
    "9.4": ("payments", 2), "9.5": ("payments", 3),
    "10.1": ("service", 1), "10.4": ("service", 2), "10.5": ("service", 1),
    "5.1": ("technology", 1), "11.1": ("technology", 3), "11.2": ("technology", 3),
    "11.3": ("technology", 3), "11.4": ("technology", 3), "11.5": ("technology", 3),
    "12.6": ("finance", 1), "12.7": ("finance", 2),
    "12.1": ("governance", 1), "12.5": ("governance", 1),
}
REGISTRY = {code: replace(spec, function=TAGS[code][0], depth=TAGS[code][1])
            for code, spec in REGISTRY.items()}

LOAN_DECISIONS = ("12.6", "12.7")
RETURN_DECISION = "7.6"     # stock back to the supplier, in games that offer it


class Resolver:
    """Turns submitted decisions into the resolved values modules read."""

    def __init__(self, preset: str = "advanced", round_: int = 1,
                 overrides: dict[str, dict] | None = None):
        # ``preset`` names the game's module. The four original presets are
        # e-commerce modules with exactly their old decision sets.
        from .learning_modules import get_module
        self.preset = preset
        self.module = get_module(preset)
        self.round = round_
        self.overrides = overrides or {}

    def enabled(self, code: str) -> bool:
        spec = REGISTRY[code]
        cfg = self.overrides.get(code, {})
        if "enabled" in cfg:
            return bool(cfg["enabled"])
        return self.module.enables(spec.code)

    def unlocked(self, code: str) -> bool:
        spec = REGISTRY[code]
        unlock = self.overrides.get(code, {}).get("unlock_round", spec.unlock_round)
        lock = self.overrides.get(code, {}).get("lock_round")
        if lock is not None and self.round > lock:
            return False
        return self.round >= unlock

    def resolve(self, submitted: dict[str, object],
                held: dict[str, object] | None = None) -> dict[str, object]:
        """`held` is what a lever left blank or closed runs on instead of its
        default (founding.held_choices). A default the instructor set comes first."""
        out: dict[str, object] = {}
        for code, spec in REGISTRY.items():
            if self.enabled(code) and self.unlocked(code) and code in submitted:
                out[code] = submitted[code]
            else:
                out[code] = self.overrides.get(code, {}).get(
                    "default_when_disabled",
                    (held or {}).get(code, spec.default_when_disabled))
        return out
