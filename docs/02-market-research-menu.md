# 02 — Market Research Menu

The Markstrat mechanism, ported. Teams buy information from a priced menu each
round. Every study has a **cost**, a **lag**, and an **error band**. Some have
**systematic bias**, not just noise.

**As built (engine 2.16.0).** The tables below say what each study returns today. Where
new games (`engine_repairs`) and older games differ, both are given. There are no
subscriptions. A team that buys at set-up pays half price for MR-01, MR-06, MR-11 and MR-15.

**Design intent:** the lesson is not "research is good." It is *"what is this
answer worth to me, and how wrong might it be?"* A team that buys everything
runs out of cash. A team that buys nothing flies blind into the Round 6 price war.

---

## What teams get free

Free data is real but **partial and partly biased** — which is the point.

| Free | Accurate? |
|---|---|
| Own P&L, cash flow, balance sheet | Exact |
| Own sessions, CR, AOV, orders, revenue | Exact |
| Own inventory position and stock-outs | Exact |
| Own rating and NPS | Exact |
| Own return rate and delivery success | Exact |
| **Platform-reported ROAS** | **Overstated by 32%, every month** |

The platform-ROAS bias is the single most instructive line in the sim. Teams
optimise against it for four rounds, then buy **MR-12** and discover their
best-performing channel was mostly claiming credit for organic demand.

---

## The menu

Lag 0 = delivered with this round's results. Lag 1 = delivered one round later.
Error band ≈ 95% interval on the reported figure.

### Tier 1 — Market & Competition

| Code | Study | Tells you | Price (PKR) | Lag | Error | Notes |
|---|---|---|---|---|---|---|
| MR-01 | Category Demand & Seasonality | Orders, basket and worth of each category this month, **next 3 rounds' seasonal index** | 150,000 | 0 | ±8% | Covers three months, so it pays when bought every third month and loses when bought every month |
| MR-02 | Competitor Price Tracker | The market's average price per product, after discounts | 50,000 | 0 | ±3% | One figure, not team by team. In games with price memory it also says what stores like yours charge (`03`, mechanism 14) |
| MR-03 | Market Share Report | Your share of all the teams' net revenue | 60,000 | 0 | ±5% | Your own share only |
| MR-04 | Competitor Ad Spend Estimate | What an average rival team spends on Meta, Google, TikTok and brand together | 75,000 | 0 | ±20% **and biased −10%** | Deliberately unreliable. Teaches that competitive intel is an estimate |
| MR-05 | Category Signal Report | Whether a scheduled event comes next month, and which | 45,000 | 0 | None | Catches 60% of scheduled events (EV-01 to EV-09). It never warns of chance events |

### Tier 2 — Customer & Brand

| Code | Study | Tells you | Price | Lag | Error | Notes |
|---|---|---|---|---|---|---|
| MR-06 | Segment Size & Needs | New games: segment sizes, the price each accepts from a new and a proven brand, and how strongly worth, price, stock and range move it. Older games: segment sizes and attribute weights | 90,000 | 1 | None | The exact values the engine uses, and they do not change during a game |
| MR-07 | **Brand Perception Tracker** | One figure: your own largest gap between what people expect and what you deliver, across quality, value and delivery | 75,000 | 0 | ±7% | **Core study.** The only way to see the gap before it bites |
| MR-08 | Brand Funnel Study | One figure: your brand equity, 0 to 1 | 60,000 | 1 | ±8% | From month 2. Shows what 3.9 brand spend is building |
| MR-09 | NPS & CSAT Deep-dive | Your NPS | 30,000 | 0 | ±5% | The monthly report already shows it exactly |
| MR-10 | Cohort & Churn Analysis | One figure: the share of your customers who leave each month, before service and CRM effects | 40,000 | 0 | ±4% | High when many of them came on deep discounts |

### Tier 3 — Channel & Marketing

| Code | Study | Tells you | Price | Lag | Error | Notes |
|---|---|---|---|---|---|---|
| MR-11 | Channel CAC & ROAS Benchmark | The average cost of a new customer across the teams | 50,000 | 0 | ±10% | Tells you if your CAC is bad or the market's is |
| MR-12 | **Attribution Study (MMM-lite)** | New games: extra net revenue for each rupee of Meta, Google and TikTok ads, against the same month without ads. Older games: net revenue for each rupee of marketing. Both beside the platform figure | 110,000 | 1 | ±12% | One figure for all channels, from month 2 |
| MR-13 | Marketplace Ranking Report | New games: your share of the marketplace's visitors, and your rank among listed teams. Older games: your share of all the teams' net revenue | 25,000 | 0 | ±5% | From month 3. No reading unless 4.1 is on |
| MR-14 | Creative Effectiveness Pre-test | Your creative quality, 0 to 1, after this month's creative spending | 20,000 | 0 | ±10% | It arrives with the month's results, so it informs next month's ad budgets |

### Tier 4 — Operations & Product

| Code | Study | Tells you | Price | Lag | Error | Notes |
|---|---|---|---|---|---|---|
| MR-15 | Delivery & Logistics Benchmark | The share of your parcels delivered, for your courier mix. New games also show the share your couriers state | 30,000 | 0 | ±4% | The two differ in months with EV-01 or EV-19 |
| MR-16 | Return Reason Analysis | Your return rate. New games split it into expectation, quality and ordinary returns | 22,000 | 0 | ±3% | Not by product |
| MR-17 | Supplier & Lead Time Intelligence | **How much slower suppliers will be in the next 2 rounds** | 50,000 | 0 | None | Shows the Round 5 delay 70% of the time. A miss reads as normal |
| MR-18 | Product Concept Test | How well your range fits what shoppers want | 70,000 | 1 | ±15% | From month 3. **Not sold in new games**: there is no private label to launch |

### Tier 5 — Premium & Conditional

| Code | Study | Tells you | Price | Lag | Error | Notes |
|---|---|---|---|---|---|---|
| MR-19 | Full Competitive Dossier | MR-02 + MR-03 + MR-04 **plus competitor stock position** | 200,000 | 0 | As each part | The stock figure is the average weeks of stock rivals hold. Each part keeps its own error and bias, so MR-04 is no sharper here. Costs 15,000 more than the three bought separately |
| MR-20 | Q-Commerce Readiness | The average of your on-time delivery and your in-stock rate | 90,000 | 0 | ±10% | From month 4. **Not sold in new games**: there is no quick commerce to enter |

---

## Economics of the menu

| | PKR |
|---|---|
| Buy everything, one round, older games | 1,342,000 |
| Buy everything, one round, new games | 1,182,000 |
| Round-0 monthly marketing budget | 1,800,000 |
| Starting cash | 13,000,000 (12,000,000 in games begun before 2026-10-18) |

Buying the full menu every month would consume roughly **the entire starting cash**
in eleven months. The budget constraint is real and
binding, which is the whole design.

## Subscriptions - design only, not built

Any study may be bought as a **3-round subscription at 2.5× single price**
(≈17% saving), delivered automatically each round.

Teaches commitment vs flexibility: cheaper per unit, but you are locked in when
Round 6 turns out to need completely different information.

---

## Implementation rules

These matter more than the prices. Get them wrong and the mechanism breaks.

1. **Seeded noise.** Reported value = true value × (1 + ε), with
   ε ~ Normal(0, σ) and σ = (error band) / 2. The seed must be
   `hash(run_id, team_id, round, study_code)` — **fixed**, so re-buying the same study in
   the same round returns the identical number. Without this, teams re-buy to
   average out the noise and the uncertainty lesson evaporates.

2. **Bias is separate from noise.** MR-04 reports at 0.90 × true before noise is
   applied. Platform-reported ROAS reports at 1.32 × true. Neither is ever
   corrected by re-purchase. Bias is a *property of the source*, and teams should
   learn to distinguish "noisy" from "wrong in a consistent direction."

3. **Lag is enforced at delivery, not at purchase.** A Lag-1 study bought in
   Round 4 shows Round 4 data, delivered with Round 5 results. It is history by
   the time you read it. This is exactly why MR-12 is hard to use well.

4. **Purchases are visible in the P&L, invisible to rivals.** Research spend hits
   your opex. No team sees another's research purchases — including via MR-19.

5. **Age.** Every study carries the month it describes. Segment weights do not
   change during a game, so MR-06 does not go out of date (the design had them drift).

6. **No refunds, no previews.** Study descriptions state what the study covers,
   never what it will say.

---

## Why this is the best-value mechanism to build

Roughly two days of engine work. In exchange it delivers:

- A hard budget trade-off every single round
- The distinction between data and information
- The distinction between noise and bias
- A reason to plan two rounds ahead (lags)
- A debrief slide that ends the argument: *"Team 4 spent PKR 2.1M on research
  across ten rounds and finished first. Team 7 spent PKR 180k and finished
  seventh, and spent Rounds 6 through 9 reacting to things Team 4 saw coming."*

No other single mechanism in the specification returns as much teaching value
per hour of build.
