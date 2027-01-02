"""The state vector.

Modules read and write this; nothing else is shared between them. Keeping it
explicit is what makes the Expert tier additive rather than a rewrite
(docs/06-build-sequencing.md).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Cohort:
    """One acquisition cohort, tracked individually (docs/07 M12).

    LTV is computed from these, never from a formula applied to averages.
    """
    acquired_round: int
    channel: str
    active: float
    churn_base: float
    freq: float
    cumulative_contribution: float = 0.0


@dataclass
class TeamState:
    team_id: str

    # Finance
    cash: float = 25_000_000.0
    credit_drawn: float = 0.0
    cod_receivable: float = 0.0
    mp_receivable: float = 0.0
    payables: dict[int, float] = field(default_factory=dict)
    receivables: dict[int, float] = field(default_factory=dict)

    # Demand-side stocks
    brand_equity: float = 0.50
    creative_quality: float = 0.50
    ux_score: float = 0.50
    # The tech stack chosen at founding caps how good the store can get.
    ux_ceiling: float = 0.75
    # What each lever ran on last month, carried into this month for any lever
    # the team leaves alone (rules v2). Empty before the first v2 month.
    standing: dict = field(default_factory=dict)
    rating: float = 4.10
    nps: float = 24.0

    # Perception vs reality (docs/03 mechanism 2)
    quality_actual: float = 0.60
    quality_perceived: float = 0.60
    value_actual: float = 0.50
    value_perceived: float = 0.50
    delivery_actual: float = 0.62
    delivery_perceived: float = 0.62

    # Operations
    inventory: dict[str, float] = field(default_factory=dict)
    active_skus: list[str] = field(default_factory=list)
    open_pos: list[dict] = field(default_factory=list)
    # A founded team's launch order (founding.place_launch_order); empty for a
    # going concern, and absent from worlds saved before it existed.
    launch_order: dict = field(default_factory=dict)
    # Stock going back to the supplier at the start of the next month run:
    # {sku: {"units", "refund", "fee"}}. Set by the app, used up by M3.
    stock_returns: dict = field(default_factory=dict)
    # Money back for a technology lever withdrawn from the game (dynamic
    # pricing): {"amount", "what"}. Set by the app, paid into cash by M15 the
    # month it runs, then cleared. Absent from worlds saved before it.
    tech_refund: dict = field(default_factory=dict)
    # Products added to the range (decision 1.3), waiting for their first
    # order to land: {sku: month it goes on sale}.
    pending_lines: dict = field(default_factory=dict)
    # Items in this store's typical order against the market's, from the
    # categories its orders came for (M7, category pools). None until known.
    basket_factor: float | None = None
    # How far items per order follow shoppers' budgets when the range carries
    # only the dearer or cheaper lines of a category (mix.store_basket). M0 sets
    # it each month; 0 off the positioning rules and in older saved worlds.
    shopper_budget: float = 0.0
    # What customers have come to believe the brand is worth, 0 to 1, and the
    # segments its customers come from (positioning.py). None until first run.
    market_standing: float | None = None
    customer_mix: dict = field(default_factory=dict)
    # How far above the fair price this store was, month by month, as far back
    # as customers remember (positioning.judge_prices). Empty until the first
    # month on the rule, and absent from worlds saved before it.
    price_gaps: list[float] = field(default_factory=list)
    warehouse_capacity: float = 6_000.0
    cs_agents: int = 4
    cs_backlog: float = 0.0

    # Customers
    cohorts: list[Cohort] = field(default_factory=list)

    # Capability projects
    projects: list[dict] = field(default_factory=list)
    capabilities: set[str] = field(default_factory=set)

    # Carried history - several effects are explicitly lagged
    adstock: dict[str, float] = field(default_factory=dict)
    brand_spend_history: list[float] = field(default_factory=list)
    delivered_prev: float = 0.0
    # What last month's delivered orders held, {sku: {"units", "cost"}}: what
    # this month's returns come from (M11, games on engine_repairs).
    delivered_units: dict = field(default_factory=dict)
    # What a currency shock has added to the cost of the stock on the shelf and
    # of the parcels on their way back to it, {sku: multiplier} (M3, EV-09).
    fx_index: dict = field(default_factory=dict)
    pending_fx: dict = field(default_factory=dict)
    pending_gap_penalties: dict[int, dict] = field(default_factory=dict)
    # Written by M13, read by M12 the FOLLOWING round. These lived in ctx,
    # which is rebuilt every round, so M12 - which runs first - always read
    # zero and neither retention spend nor service failure ever touched churn.
    experience_penalty: float = 0.0
    predictions: list[dict] = field(default_factory=list)
    reports: dict[int, dict] = field(default_factory=dict)
    # Studies bought but not yet delivered. Each entry carries the report as it
    # was measured on the day it was bought, so a lagged study arrives stale
    # rather than arriving empty or arriving rewritten with today's numbers.
    queued_reports: list[dict] = field(default_factory=list)
    in_administration: bool = False
    founding: object | None = None
    brand_name: str = ""
    price_multiplier: float = 1.0
    # How the team's Round 0 sourcing and positioning move its landed cost.
    # 1.0 for a going-concern game, which has no founding round.
    cost_multiplier: float = 1.0
    # Large regular orders earn a supplier discount (lowcost.py): the last three
    # months' units, and what they take off this month's stock cost.
    buying_log: list[float] = field(default_factory=list)
    buying_discount: float = 0.0
    # How the business is run (operating.py): the model in force this month and
    # the one chosen for next. None before the first month and off the rules.
    ops_model: str | None = None
    ops_planned: str | None = None
    # Sourcing is chosen per product, so its consequences are per product:
    # what a unit costs, how exposed it is to the rupee, and how long it takes
    # to arrive. Empty for a going-concern game, which sources nothing itself.
    sku_sourcing: dict[str, str] = field(default_factory=dict)
    sku_cost_index: dict[str, float] = field(default_factory=dict)
    lead_time_multiplier: float = 1.0
    # What the buyer thinks the lead time is, which is what they plan against.
    # It only catches up with a shock after deliveries have actually run late,
    # so a slip costs a month of cover before the policy absorbs it.
    lead_time_belief: float = 1.0
    # What the team charges for each product, set in Round 0. Empty means the
    # team never priced anything itself, so the catalogue's reference price
    # scaled by the positioning tier stands in.
    sku_prices: dict[str, float] = field(default_factory=dict)
    traffic_multiplier: float = 1.0
    last_discretionary: dict[str, float] = field(default_factory=dict)

    # Per-round results, appended by M14/M15/M17
    history: list[dict] = field(default_factory=list)


@dataclass
class WorldState:
    run_id: str
    round: int = 0
    category_size: float = 0.0
    incumbents: list[dict] = field(default_factory=list)
    active_events: list[dict] = field(default_factory=list)
    teams: dict[str, TeamState] = field(default_factory=dict)
    market_spend: dict[str, float] = field(default_factory=dict)
    market_avg_price: float = 3_000.0
    market_avg_aov: float = 3_000.0
    # The basket (items against units_per_order) those orders held on average.
    market_avg_basket: float = 1.0
    # The month this game's rules v2 start: 1 for a new game, the next month
    # for a game already under way when the rules changed (see ecomsim.version).
    rules_from: int = 1
    # Whether teams may add or drop products during the game (decision 1.3).
    # Off for a game that started before it existed.
    range_changes: bool = False
    # Whether purchase orders are costed with cogs_scale, as cost of goods is.
    # A world built from now on says so (bootstrap.new_world); a world saved
    # before it has no such attribute and reads this class default, False.
    scaled_purchases: bool = False
    # Whether prices are judged like for like - against the same products at
    # catalogue price - with no floor under the price response (ecomsim.pricing).
    # Same pattern: new worlds say so, older saved worlds read False.
    fair_pricing: bool = False
    # Category demand pools (docs/03): shoppers come for a category, so a store
    # competes only for the categories it sells. Off for games already trading.
    category_pools: bool = False
    positioning_rules: bool = False
    # The engine 2.16.0 repairs: every unit shipped is kept, restocked or
    # written off once, and the payment and service choices made at set-up
    # hold until changed. Off for games already trading.
    engine_repairs: bool = False
    # Cash on delivery as it works in Pakistan (ecomsim.cod, engine 2.17.0).
    # Needs engine_repairs. Off for games already trading.
    cod_rules: bool = False
    # Whether borrowing is a decision (ecomsim.loans): the team approves a loan
    # each month, spending is cut to what it can fund, and spare cash repays.
    # Older saved worlds read False and keep the automatic credit line.
    loans: bool = False
    # Withdrawn technology levers whose cost has been refunded (m04_capability
    # .WITHDRAWN): the refund is paid once, the month after the withdrawal.
    withdrawn_refunded: frozenset = frozenset()
    category_scale: float = 1.0
