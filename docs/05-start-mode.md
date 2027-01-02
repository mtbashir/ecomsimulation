# 05 — Start Mode: Going Concern vs Founding Round

Two supported ways to begin, set by `START_MODE`.

| Mode | Begins with | First operating round | Suits |
|---|---|---|---|
| `going_concern` | Identical running business, no setup | Round 1 | Short modules; a first cohort while the model is still being calibrated |
| `founding` | **Round 0 setup**, then operations | Round 1 | Full semester; *E-Commerce in Practice*; returning cohorts |

`docs/00-game-world.md` describes `going_concern`. This document specifies
`founding` and the reasoning for preferring it.

---

## Why not build from absolute zero

The intuitive version — teams start with nothing and build a business across
Rounds 1–12 — fails for four reasons, and it is worth naming them because the
failure is not obvious until it has wasted a cohort.

1. **No feedback loop when it matters most.** The first three rounds produce
   almost no operating data. Teams make their most consequential decisions
   (positioning, category, sourcing) at the exact moment they understand the
   model least, and do not learn whether they were right until Round 5.
2. **Variance becomes fate.** A poor founding choice made in ignorance
   compounds. By Round 4 two teams are uncatchable and three are disengaged.
3. **The engine misbehaves at near-zero scale.** Share models, CAC curves and
   cohort retention are all unstable at tiny volumes. Round 1 with 40 orders
   produces noise, not signal.
4. **It teaches the wrong subject.** Building from zero teaches startup
   formation. The course teaches e-commerce management. These are different
   skills and the operational interconnection chain — the spine of this sim —
   only becomes visible at scale.

The answer is not "no founding decisions." It is **founding decisions made with
a projection, at a scale where the engine works.**

---

## Round 0 — the Founding Round

All teams receive **identical capital and identical constraints**, then make
bounded founding choices that produce *different but balanced* starting
positions. Operations begin in Round 1.

### Design principle

> **Year 0 differentiates strategy, not endowment.**

Every valid founding configuration must be viable. Teams should end Round 0
with different *shapes* of business — not different *sizes*. Premium positioning
yields lower volume, higher margin, higher repeat, higher CAC, slower growth.
Value positioning yields the inverse. Neither is correct.

This preserves the comparability that makes `going_concern` attractive while
delivering the ownership and founding lessons it lacks.

### Endowment (identical for all teams)

| Item | Value |
|---|---|
| Founding capital | PKR 13,000,000 (games set up from 2026-10-18; a game begun earlier keeps PKR 12,000,000) |
| Monthly payroll budget | PKR 1,400,000 |
| Available SKU catalogue | 20 products in five categories (as built; the design had 40) |
| Time to launch | Round 0 is setup; no revenue |

### Opening position of a founded team

A founded team opens month 1 with what its set-up bought, plus one thing it
did not pay for out of capital: a **launch order**. It is a month of baseline
demand for the team's own range, at its own landed cost, placed at set-up on
the supplier's normal terms. It lands at the start of month 1 and is owed once,
as the terms fall due (months 1 and 2). It keeps month 1 at the scale the
engine is built for, whatever the inventory allocation, which is what keeps
founding choices from becoming differences in size.

Customers and brand awareness are carried from the going-concern baseline on
purpose: building from zero is what this design rejects (above).

Before engine 2.1.0 a founded team instead inherited the going-concern
template's whole pipeline: an order of the catalogue's range rather than its
own, suppliers owed for that order and the one before it, and couriers owing
COD for sales it never made. Games that started trading on that opening keep
it (`game.launch_order = 0`); a new game opens with the launch order.

### Round 0 decision set (14 decisions)

| # | Decision | Type | Effect |
|---|---|---|---|
| D0.1 | Brand name & positioning statement | TEXT | Ownership. Lightly graded |
| D0.2 | Category focus — pick 2 of 5 | MULTI | Skincare / Haircare / Home care / Personal hygiene / Baby care. **As built (2026-10-15):** not asked for - it is read off the opening range (D0.6) as the two categories the range leans on most, and it does not filter the catalogue or set margins and returns |
| D0.3 | Target segment priority — rank | RANK | Two segments. The store draws them more strongly |
| D0.4 | Positioning tier | SELECT | Value / Mainstream / Premium. Sets the suggested prices, unit cost, opening quality and rating. It can change any month (1.5) |
| D0.5 | Business model | SELECT | Own-site D2C / Hybrid / Marketplace-first. **As built** it changes only the visits to the team's own site, x1.12 / x1.00 / x0.82. Selling on the marketplace is decision 4.1 |
| D0.6 | Opening assortment | MULTI | 12–18 products from the catalogue of 20 |
| D0.7 | Sourcing strategy | SELECT | Local / Import / Mixed, product by product. Cost, lead time, FX exposure |
| D0.8 | Capital allocation | CURR ×4 | Inventory / marketing / technology / reserve. Must sum to the founding capital (PKR 13M; PKR 12M in games begun before 2026-10-18) |
| D0.9 | Technology stack | SELECT | Basic (PKR 400k, UX ceiling 0.55) / Standard (1.2M, ceiling 0.75) / Custom (2.8M, ceiling 0.92). All are live at once; the custom site starts weaker (0.42 against up to 0.62) |
| D0.10 | Fulfilment model | SELECT | 3PL (no capex) / Own warehouse (PKR 2.4M capex). **As built** the warehouse gives no lower cost per order and no extra capacity: the 3PL share (8.2) sets both |
| D0.11 | Payment setup | SELECT ×2 | COD on/off; gateway A/B/C, which differ in success rate and not in fee. In new games both run from month 1 until the team changes them (9.1, 9.3); in older games month 1 runs on the defaults |
| D0.12 | Headcount allocation | NUM ×4 | Marketing / Ops / CS / Analytics, 0 to 50 each. In new games the CS number is the service team from month 1 (10.1). The other three are a record of the plan and change nothing |
| D0.13 | Founding research | MULTI | Reduced menu — MR-01, MR-06, MR-11, MR-15 at **50% price**, paid from opening cash, readable at once, not returnable. They describe the market an average store would open into |
| D0.14 | Business plan memo | TEXT | Free text, with two Round-12 targets: repeat order share and cost per new customer |

### The pro-forma preview

**This is the mechanism that makes Round 0 safe.** Before committing, teams see
a live projection of their resulting Round 1 position from their current
choices: projected sessions, conversion rate, orders, AOV, gross margin,
contribution margin, monthly burn and runway.

They can iterate freely until they submit.

The preview is a **projection, not a promise** — it assumes market-average
competitive intensity and ignores rival behaviour entirely. Reality in Round 1
will deviate, sometimes sharply. That gap is the first lesson of the run, and
it lands far better than being blindsided.

### Balance constraints on Round 0

The three allocation limits are enforced, and platform plus warehouse must fit inside
technology plus reserve. The three projected limits are design only: a team sees the
projection and may submit whatever it shows.

| Constraint | Threshold |
|---|---|
| Projected Round 1 revenue across all valid configs (not enforced) | Within ±15% of PKR 12,000,000 |
| Projected contribution margin (not enforced) | ≥ 4% |
| Projected runway at Round 1 burn (not enforced) | ≥ 8 rounds |
| Technology allocation | ≤ 55% of capital |
| Inventory allocation | ≥ 25% and ≤ 60% of capital |
| Reserve allocation | ≥ 10% of capital |

The inventory floor and reserve floor exist because, given a free hand, roughly
a third of teams will allocate ~80% of capital to inventory and be insolvent by
Round 3. That is a real lesson, but it is better taught by a Round 4 cash
squeeze than by elimination in Round 3.

### Reversibility

Most Round 0 choices can change later. The table gives the engine as built.

Range changes (1.3) apply to games set up from engine 2.1.0 on
(`game.range_changes`); a game already trading keeps the range it founded.
In a game that allows them, any stock of a product outside the range - one
dropped, or still landing after it was dropped - goes back to the supplier the
month it is on the shelf, refunded less the fee.

| Decision | Reversible? | Switching cost |
|---|---|---|
| D0.2 Category focus / D0.6 Opening assortment | Yes, from Round 3, product by product (decision 1.3, engine 2.1.0) | An added product waits for its first order to land (about a month, paid on supplier terms); a dropped product's stock goes back at a 20% restocking fee (`range_restocking_fee`). Range stays 12–18 |
| D0.4 Positioning tier | Yes, any month (1.5) | No fee. In positioning games standing is earned over about four months |
| D0.5 Business model | No | The effect on own-site visits lasts all game. Marketplace selling (4.1) can change each month |
| D0.7 Sourcing | Yes, in the price grid (1.1) | None |
| D0.9 Tech stack | No | Website spending (5.1) moves the site towards the stack's ceiling |
| D0.10 Fulfilment | No | The 3PL share (8.2) can change each month |
| D0.11 Payments | Yes (9.1, 9.3) | None |
| D0.12 Service team | Yes (10.1) | None |

**Repositioning is slow because standing is slow, not because the choice is locked.** A
team can claim a new tier at once. Shoppers accept its price only once product quality,
creative, brand spending, service and delivery have earned it (`03`, mechanism 9).

---

## Scoring treatment

Round 0 is **not scored directly.** Two indirect effects:

1. The set-up plan (D0.14) earns no marks. The 2 memo marks come from the monthly
   board memo (12.5).
2. **The Round-0 targets become the Round-12 benchmark.** The closing review
   asks each team to explain the variance against the targets they set
   themselves in Round 0.

That second mechanism is the strongest pedagogical closing available. *"You
committed to 30% repeat rate and PKR 620 CAC. You delivered 19% and PKR 940.
Walk us through what you got wrong and when you should have known."*

No externally imposed benchmark carries the same weight as one the team wrote
itself twelve rounds earlier and then forgot about.

---

## Cost of adding Round 0

| | |
|---|---|
| Contact time | +1.5 to 2 hours |
| Build effort | ~2 weeks (the pro-forma preview is most of it) |
| Engine impact | Moderate — Round 0 produces an initial state vector; the round engine itself is unchanged |

The pro-forma preview is the part that must not be cut. Without it, Round 0
becomes a blind lottery and reintroduces the exact failure mode that
building-from-zero was rejected for.

---

## Decision — LOCKED

**`founding` is the build target and the default.** Equal capital, 14 founding
decisions, pro-forma preview, then 12 operating rounds.

`going_concern` remains available as a configuration and costs almost nothing
to retain, since it is simply Round 0 skipped with a fixed initial state vector.
Two uses for it:

- **Engine calibration.** While tuning parameters, an identical start across
  all teams isolates decision effects from founding-configuration effects.
  Balance work should be done in `going_concern` even though students never
  see it.
- **Short modules.** A 6-week guest module has no room for a founding round.

Neither changes what gets built. `founding` is the product.
