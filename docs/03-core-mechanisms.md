# 03 — Core Mechanisms

The four mechanisms adapted from Markstrat, specified for implementation, and
three more the live course added: working capital, the cost of stock, and the
channels beyond the team's own site. Mechanism 1 (paid market research) is
specified separately in `02`.

**What is built (October 2026).** Mechanisms 1, 2, 5, 6 and 7 run in the engine.
Mechanism 3 runs for the AI modules (G11) only; private label, the mobile app
and warehouse capacity were never built. Mechanism 4, Quick Commerce, is design
only. Each section says so where it applies; `01-decision-list.md` maps every
designed field to what became of it.

---

## Mechanism 2 — Perception vs Reality

Markstrat's signature: advertising moves *perception*, R&D moves *physical
reality*, and the gap between them is where the teaching happens.

**As built, in short.** Over-promising works as the table below says, in games on
`engine_repairs`. In older games only the rating and return effects work as written. The
under-marketing penalty is gone from new games: being better than people think costs
nothing. Older games still lose some visits. No game raises CAC for it directly.

### Three tracked dimensions

Each carries a **perceived** and an **actual** score, both 0–1.

| Dimension | Actual driven by | Perceived driven by |
|---|---|---|
| Quality | SKU quality tier (1.5), QA spend (7.4), supplier (7.2) | Creative quality (3.8), brand spend (3.9), influencer tier (3.5), packaging (8.5), review scores |
| Value | Net price vs segment willingness to pay | Discount depth (2.2), promo participation (2.3), price anchoring history |
| Delivery reliability | Courier success × SLA attainment (8.3, 8.4) | Delivery promise (8.4), UX messaging (5.1), review sentiment |

### The gap rule

Let `G = Perceived − Actual` on each dimension.

**Over-promising (G > +0.15):**

| Effect | Lag |
|---|---|
| Rating falls proportional to G | 1 round |
| Return rate rises (expectation returns) | 1 round |
| Repeat rate falls | 2 rounds |
| Brand equity stock decays faster | 3 rounds |

**Under-marketing (G < −0.15):**

| Effect | Lag |
|---|---|
| Traffic growth capped below what spend should deliver | Immediate |
| CAC rises — you pay for clicks that don't convert on trust | Immediate |
| Operational investment earns no share gain | Immediate |

The design punished both. A sim that only punishes over-promising
teaches "under-promise and over-deliver," which is not actually good advice —
it means you have paid for capability nobody knows you have. New games dropped the
second penalty because it fell on most honest stores (engine 2.16.0).

### Visibility

Teams see the results of a gap, such as rating and returns, for free. They see the gap
itself only through **MR-07** (PKR 75,000), as one figure: the largest of the three.

### Closing the gap

Perception moves at ~25% of the distance to actual per round when marketing
is aligned. Reality moves faster — one supplier change shifts actual quality
within one lead time. So **reputation lags reality in both directions**, which
is the realistic and useful lesson.

---

## Mechanism 3 — Projects: lead time, sunk cost, failure risk

No capability is instant. Every capability investment is a **project**.

### Project properties

| Property | Meaning |
|---|---|
| Capex | Paid **at commitment**, in full, non-refundable |
| Lead time | Rounds until it goes live |
| Ongoing cost | Monthly from go-live |
| P(success) | Rolled **at completion**, not at commitment |
| Benefit band | Range, drawn on success |
| Abort | Allowed any round. Refunds 0%. |

The project register covers G11 AI modules, 5.3 mobile app, 8.1 warehouse
capacity, and 1.3 private-label development.

**As built.** Only the G11 AI modules are projects (`m04_capability.PROJECTS`);
abort is not offered. A build that fails is not refunded, and ticking the
decision again starts - and pays for - a new build. Since 2026-10-22 every build
is visible: the team report has a *Technology projects* section (started, paid,
building / live / failed), each AI decision on the form says what the team owns
and what Yes would cost, and the console lists every team's builds and the money
lost on failures. Dynamic pricing (11.3) was withdrawn the same day: nothing in
the engine ever read its benefit, so it cost PKR 3.8M and PKR 300k a month for
no effect. It is in no preset, never built or charged (`WITHDRAWN`), and what
each team paid - every build and the running cost of each month it was live -
was refunded once, in cash, in the month after the withdrawal.

### Private-label development (the Vodites analogue) - design only, not built

| Property | Value |
|---|---|
| Minimum viable budget | PKR 2,500,000 (below this, P(success) = 0) |
| Lead time | 3 rounds at minimum budget; 2 rounds at PKR 4,000,000+ |
| P(success) | 0.55 at minimum, rising to 0.85 at PKR 5,000,000 |
| Benefit | Gross margin 58% vs 38% on resold SKUs |
| Risk | On failure: capex lost, one round of team attention lost |
| Hidden risk | If launched without **MR-18**, 40% chance the concept misses segment demand and sells at ~30% of forecast |

**Buying up P(success) with budget is the key teaching point.** Most teams fund
at the minimum, because the minimum is visible and the probability curve is not
— the curve is only revealed in debrief. Teams that reason about expected value
rather than sticker price outperform, and that is worth an entire class session.

### Obsolescence - design only

As built, a working module gives the same benefit whenever it was started: about 7% larger
orders (11.1), 40% less forecast error (11.2) and 2.5 times the contacts each agent can answer
(11.4). Only the first live month of 11.1 reads the band and the reduction below. Starting
late costs months of use, not strength.

AI modules built in Rounds 2–3 deliver 100% of their benefit band. The same
modules bought in Round 8 deliver ~60%, because rivals have them and the
advantage has competed away. Early commitment under uncertainty beats late
commitment under certainty — the central lesson of capability investment.

---

## Mechanism 4 — The second market (Quick Commerce, opens Round 5) - design only, not built

Announced at Round 3 ("a category signal"), opens at Round 5.

### Why a second market

It forces the portfolio question Markstrat forces with Vodites: *do I defend a
declining-margin core, or fund an unproven, capital-hungry adjacency?* Neither
answer is correct. The correct behaviour is sizing the bet against your cash
position and your core's defensibility.

### Q-Commerce economics (deliberately inverted vs core)

| | Core e-commerce | Quick Commerce |
|---|---|---|
| AOV | PKR 3,000 | PKR 900 |
| Gross margin | 38% | 29% |
| Order frequency | 1.4 / customer / quarter | 3.8 / customer / quarter |
| Fulfilment cost / order | PKR 175 | PKR 260 |
| Delivery SLA | 3 days | 60 minutes |
| Return rate | 9% | 2% |
| COD share | 62% | 38% |
| Capex to enter | — | PKR 8,000,000 per city (dark store) |
| Lead time to enter | — | 2 rounds |
| Breakeven | — | ~1,800 orders/day/city |

Q-Com is **worse on unit economics and better on frequency and retention**. It
only pays if you reach density. A team that enters all three cities at once
runs out of cash around Round 8. A team that never enters watches the two teams
that entered one city each compound a retention advantage through Round 10.

### Competition for internal resource

Q-Com competes with the core for the same cash, the same warehouse capacity,
and the same CS headcount. It must not be modelled as a separate P&L bolted on
— shared-constraint contention is the entire point.

---

## Mechanism 5 — Working capital: the loan, the cash limit and administration

Built 2026-10-16 to 2026-10-22 (`ecomsim/loans.py`, M0 and M15). Before it, the
credit line drew itself whenever cash went below zero and nothing paid it back,
so every team borrowed without being told.

| Step | When | What happens |
|---|---|---|
| 1. Need | On the form | The month's money line by line: supplier bills falling due, the stock being ordered (a blank order priced as the engine will place it), marketing and other budgets, research, AI builds and fixed costs, less cash and money arriving. A suggested loan and a one-click Approve. |
| 2. Limit | On saving | Stock, budgets, research and AI builds must fit cash plus the approved loan (12.6). A month that does not fit cannot be submitted; it is kept as a draft and the admin page shows *changes not submitted*. A blank stock order never blocks: it buys what is left. |
| 3. Fund | Start of the month (M0) | If the money still does not fit, the stock order is cut first, then marketing and other discretionary spend. The report says by how much. |
| 4. Settle | End of the month (M15) | The month draws on the approved loan only as bills need it. Bills already owed are paid regardless: the bank covers the gap up to the PKR 24M limit and the report names it unplanned borrowing. Cash above one month of fixed costs repays the loan automatically; 12.7 repays more. Interest is 22% a year on what is drawn. |
| 5. Insolvency | End of the month | Cash still below zero with the limit used: the team is in administration (see `08-scoring.md`). It stays in until cash is back above zero with the loan under half the limit. |

Games on the automatic line (games already trading when loans arrived, until the
instructor switches them over) keep step 2 and 3 as a backstop - what is left on
the line counts as applied for - but have no 12.6 / 12.7 decisions.

**The teaching point.** Stock bought on 45-day supplier terms moves no cash when
it is ordered, so a team can commit far more than it can pay. The form now makes
the month's cash visible before it is submitted; the cut in step 3 is what a
bank does to a business that did not ask for the money it needed.

---

## Mechanism 6 — Stock and what it costs to hold

| Lever / rule | As built |
|---|---|
| Buying (7.1) | A total split by what sold, or product by product; a split below the supplier's minimum is scaled up. Stock lands the month after it is ordered at the earliest; lead time is drawn, not fixed. |
| Automatic order (7.1 blank) | Orders up to half a month of cycle stock + the believed lead time + safety cover (7.5), from a deterministic demand forecast, as far as cash and the approved loan go. Below the supplier's minimum nothing is ordered. The form shows the units and the cost before the month runs. |
| Holding cost | 2.1% of the value of stock on hand a month (`inventory_holding_rate`). |
| Ageing write-down | Cover beyond six months of sales (`inventory_obsolescence_rounds`) is written down 10% of its value a month. |
| Return to supplier (7.6) | Units product by product; the supplier keeps 50% of landed cost (`supplier_return_fee`) and refunds the rest in cash that month. |
| Range changes (1.3) | From month 3 in new games: an added product is ordered at once and goes on sale when it lands; a dropped product's stock goes back less a 20% restocking fee. |
| Off-range stock | Stock of products outside a team's range (from the going-concern opening order in the Fall-2026 game) can be sent back by the instructor from the admin page for a full refund the next month. |
| Purchase cost | Orders are costed on the same scale as cost of goods (`cogs_scale`) in games set up from 2026-10-11; older games keep the cost they started with. |

**The teaching point.** Too little stock loses orders in a good month; too much
costs every month it sits, and past six months of cover it starts to rot. The
return lever is the exit, at half price.

---

## Mechanism 7 — Channels beyond the own site

| Channel | As built |
|---|---|
| Marketplace (4.1, opens month 5) | A shared pool of marketplace shoppers split by rank (half price, half rating) between listed teams and the marketplace's own sellers, so each slice shrinks as more of the class lists. Marketplace shoppers convert 1.5x the own-site rate from the same stock. 10% of a listed team's own-site orders move to the marketplace and pay commission (14.5%). Payout 15 days after the sale. Marketplace customers buy less often, leave faster, are out of reach of CRM and buy again only while the team stays listed. |
| Affiliates and influencers (3.6) | In working-affiliate games, partners bring visitors in proportion to the rate with the same diminishing returns as paid media; 30% would have come anyway and are taken from organic; their customers churn about 20% a month; commission is paid only on sales they track. |
| Paid media by channel (3.1-3.4, 3.10) | Each channel has a buying intent that shares the paid orders out between channels (Google Search 1.8, Meta 1.0, TikTok 0.6), so CVR and CAC differ by channel; campaigns aim each budget by product and audience. |

---

## Mechanism 8 — Category markets (engine 2.4.0, resized in 2.5.0)

Shoppers come for a category. In a game with category pools on (every new
game), each category is its own market, sized in rupees. Homecare is worth
half of personal care (skincare, haircare and hygiene together):
`homecare_market_ratio`, the instructor's estimate, December 2026.

| Category | Share of the market's orders | Items in a typical order |
|---|---|---|
| Skincare | 30% | 2.0 |
| Haircare | 21% | 2.0 |
| Hygiene | 14% | 3.0 |
| Homecare | 31% | 3.0 |
| Baby | 4% | 2.0 |

**Baskets.** Household and hygiene goods are bought several at a time:
`basket_homecare` and `basket_hygiene`, 1.5x the others. *This is an
assumption, not data.* The market's average order stays at 2.4 items, the
level the economy was calibrated on. These are the figures for a store with the
category's full range. In games on the positioning rules, since engine 2.14.0, a
partial range sells fewer or more (mechanism 13). Letting the average rise instead made
every store richer and failed invariant I7. How often customers come back is
the same for every category.

**Competing.** Within each market the usual share logic applies (price,
quality, delivery, availability, brand, segment fit), segment by segment.

- A store competes only in the categories it sells.
- Depth counts, with diminishing returns: a store's pull is multiplied by (the
  share of the category's range it carries) ^ 0.5.
- Incumbents compete in every category at full depth, so a category no team
  sells goes entirely to them.
- New customers' baskets follow the category they came for; repeat customers
  buy across the store's range.
- Opening stock, launch orders, first listings and automatic orders are split
  on the same market sizes. Teams learn the sizes from MR-01, not the set-up page.

**Price above the market.** A store's net price (after its discount) is
compared, category by category and like for like, with the rest of the market.
On top of the ordinary response, the share of shoppers who stay is
exp(-6.4 x gap^2), so each point costs more than the last. Segments that pay
more start to leave later. It applies to new and repeat customers.

| Net price above the rest of the market | Orders against pricing at the market |
|---|---|
| +5% | -7% |
| +10% | -16% |
| +20% | -36% |
| +30% | -55% |
| +50% | -83% |

(Averages of 12 games, a balanced team with a home- or beauty-led range.)
Contribution peaks about 15-20% above the market, but the score peaks at 0-5%,
because growth and share pay for the margin.

**Range choice.** `tools/category_check.py` plays teams that differ only in
range, using ranges founding allows (12-18 products). A home-led range scores
79% of a beauty-led one (61% before pools): harder, not hopeless.

## Interaction summary

As designed, the four mechanisms reinforce each other (private label and
Q-Commerce were not built, so the links through them are design only):

- **MR-07** (research) is the only way to see the **perception gap** (M2).
- **MR-18** (research) is the only way to de-risk **private label** (M3).
- **MR-20** (research) is the only way to size **Q-Commerce** (M4).
- Q-Com entry (M4) competes for the cash that funds AI projects (M3).
- Over-promising 60-minute delivery (M4) opens a perception gap (M2) that
  destroys core-category ratings.

A team that treats research as an overhead to be cut will make the private-label
bet blind, enter Q-Com in the wrong city, and never see its perception gap until
ratings collapse in Round 7. That chain is the sim's spine, and it should be
drawn on one slide in the final debrief.

---

## Questions from the course

Asked by the instructor while running the Fall-2026 cohort; the index of every
question is `18-questions.md`.

### How is a team's loan approved? *(2026-10-22)*

The amount a team enters in *Working capital loan* (12.6) **is** the approval;
there is no instructor step. It is not carried: a team approves again each
month, and blank means no new borrowing. The month draws on it only as bills
need it, up to the PKR 24M limit, and spare cash repays it (mechanism 5).

### A team approved a loan this month, so why are its sales still low? *(2026-10-22)*

Stock lands the month after it is ordered at the earliest. A loan approved this
month pays for this month's order, which sells next month. If last month's order
was cut because no loan was approved, there is little or nothing on the shelf
this month whatever is approved now; that month's report says so ("Not enough
was approved to pay for the month, so we cut your stock order by PKR ...").

### If *Stock to purchase* is left blank, does the loan count the order the engine places? *(2026-10-22)*

Yes, since 2026-10-22. The loan box and the cash check price the order the
engine will place - units and cost - and the order is elastic: it buys as far
as cash and the approved loan go, never blocks a save, and the form says how
many units it will buy (or that it falls below the supplier's minimum).

### What can a team in administration still do, and does returning stock get it out? *(2026-10-22)*

It keeps selling the stock it holds, and its running and per-order costs are
paid automatically. It cannot raise marketing, CRM, website or quality spend
above half of the month before, start AI builds or buy research, and the cash
check refuses spending its cash cannot cover. Without marketing its customers
drift away gradually rather than at once: organic, returning and marketplace
visitors keep coming while brand equity decays.

Returning stock (7.6) brings back half its cost in cash, but a team leaves
administration only when cash is back above zero with the loan under half the
limit; when the hole is bigger than everything the stock is worth, no return
can do that. Returning stock the team cannot sell is still worth it: it stops
the holding cost (2.1% of value a month) and the ageing write-down (10% a month
of the value beyond six months of cover). See also `08-scoring.md`, *Insolvency*.

### What was dynamic pricing (11.3) supposed to do? *(2026-10-22)*

It was meant to raise gross margin by 1.5-3 points, with a risk to the rating
if pricing was aggressive: the costliest AI build (PKR 3.8M, three months, PKR
300k a month, 70% chance of working). The engine drew the margin lift when a
build succeeded and stored it, but no module ever read it, so it did nothing.
It was withdrawn and every team that bought it refunded (mechanism 3).

---

## Mechanism 9 — Price, positioning and earned standing (engine 2.7.0)

The consumer-goods market rules agreed with the instructor on 24 December
2026. New games run on them (`positioning_rules`); they replace the price rule
at the end of mechanism 8 and the price terms in M7 and M8. Since engine 2.15.0
customers also remember a price above the fair one (mechanism 14), and the terms
below do not see the first part of that gap.

**Standing** (0 to 100%) is what customers believe a brand is worth. Each month
it closes 40% of the gap to what the store's work deserves, or loses 25% of the
gap when the work stops. What it deserves is half the average and half the
weakest of five scores: product quality, creatives, brand spending (full marks
at PKR 250,000 a month), delivery, and service (mechanism 11). A new brand starts at 15%. Selling on
discount from a shelf price more than 10% above the market lowers it.

**The price a segment accepts**, against the market price, slides with standing:

| Segment | Unproven brand | Fully earned |
|---|---|---|
| Premium/Gifting | 0% | +60% |
| Quality Loyalists | 0% | +35% |
| Urban Convenience | 0% | +15% |
| Value Seekers | -15% | -5% |
| Deal Hunters | -30% | -25% |

The market price is half the catalogue price and half what the other sellers
charge now. Above the accepted price the share that stays is
exp(-4 x excess^2). *The limits, the pulls and the AI rivals' positions are
assumptions.*

**Sharing orders.** Each category's orders split by segment, then go to its
sellers by worth, price, stock and range. Shoppers a store cannot serve choose
again by the same rules. Conversion follows the same pull, which a strong brand
cannot lift above 1.0 (`offer_conversion_cap`). On top, a price under the market
turns more visitors into buyers whatever the brand (`low_price_lift`): 21% more
at 10% cheaper, 49% more at 20%. A store's own customers judge its price by the
segments they came from.

`python tools/position_check.py` plays eight positions against each other and
checks that a premium pays when earned and fails when only claimed. On engine 2.15.0
an earned +50% no longer makes money there, and +30% does (mechanism 14).

---

## Mechanism 10 — Buying terms and suppliers (engines 2.9.0 and 2.10.0)

A low price pays only if the store costs less to run. In games on the
positioning rules the supplier takes up to 12% off for large regular orders
(`lowcost.py`): nothing at 300 units per product per month, the whole 12% at
1,100. The volume is a three-month average, less stock sent back, times the
share of those months that had an order. It applies to orders, cost of goods and
refunds from the following month.

**The cheapest supplier has a price.** Supplier A is 12% cheaper and its stock is
worse. `supplier_quality_pull` (2.0) carries the gap to the baseline supplier
into product quality: Supplier A takes 12 points off a store's quality score and
Supplier C adds 6. Quality moves standing, ratings and returns. So Supplier A
adds little profit for a premium or mainstream store and costs both points in
the score, and it pays a low-cost store that spends on quality checks. Its longer delivery changes little:
both 21 and 14 days land the next month.

---

## Mechanism 11 — Overheads as a choice, and strategy fit (engine 2.11.0)

**How you run the business (decision 10.5)** sets payroll and warehouse cost and
the service customers meet (`operating.py`). It replaced an automatic saving for
no-frills shops.

| Choice | Payroll and warehouse | Service, of 1.0 |
|---|---|---|
| Lean | -45% | 0.25 |
| Standard | 0% | 0.65 |
| Full service | +35% | 1.0 |

The first choice is free and starts at once. A change starts the next month and
costs PKR 400,000, so a strategy is a commitment.

**Mismatches are punished by customers, not by decree.** Service is one of the
five things standing is earned from, and the weakest holds a brand back. A
premium price on lean overheads loses the standing that justified the price. A
low price with full service loses no customers; the store pays for something its
buyers do not value.

**Strategy fit** is 3 of the 10 decision-quality points. Price, product quality,
packaging, brand spending and overheads are each placed from low to premium, and
the four are compared with the price. Within a quarter of the scale counts as a
match. The mark is half the average match and half the worst. The monthly report
shows it with the piece most out of step.

**Market size.** These games run on a market 15% bigger (`market_lift`), set so
that an ordinary mainstream store lost about PKR 3M a year and a well-run one made
about 4M. On engine 2.14.0 the scripted stores in `tools/position_check.py` make
about -5.6M and +0.5M EBITDA a year: shopper budgets (mechanism 13) give their
default range fewer items per order. On 2.15.0, with price memory (mechanism 14),
they make about -4.6M and -3.3M: the well-run one charges 10% above the catalogue.
`market_lift` has not been re-tuned since either rule.

*The rates, service scores and market size are assumptions.*
`tools/position_check.py` runs with the costs of a real game (packaging, 3PL and
quality tier) and checks that each position pays when run to fit, and loses when
not.

---

## Mechanism 12 — Delivery fees and the free-delivery bar (engine 2.13.0)

**The rule.** An order under the store's free-delivery bar (2.4) pays PKR 200 for
delivery, and the store keeps it. Shoppers count the fee as part of the price, and
mind a rupee of it 2.5 times as much as a rupee on the shelf. Shoppers already
within 40% of the bar may add items to reach it; four in ten of them do
(`delivery.py`).

**The bar is judged against the store's own typical basket**, at this month's
prices. Baskets spread around it (log-normal, 0.5). PKR 3,000 is a light nudge for
a gift store and a wall for one that sells soap.

| Bar, against the basket | Orders that pay | Basket grows by | Felt as a price rise of* |
|---|---|---|---|
| Free delivery | 0% | 0% | 0% |
| 0.8x | 30% | 2.0% | 5% |
| 1.2x | 58% | 3.7% | 10% |
| 1.5x | 72% | 4.1% | 12% |
| 3x | 97% | 1.7% | 16% |

\* On a PKR 3,000 basket, before comparing with an ordinary seller, which is
assumed to have a bar of PKR 2,500 on a PKR 3,000 basket.

**What was wrong before.** The bar was compared with one market-wide basket of PKR
3,000, the fee was never charged, and nothing was lost up to PKR 4,500. Raising the
bar from 2,500 to 4,500 was a free PKR 2.5M to 3.9M a year for every position.

**What it does now.** The fee costs orders in every segment and most among
price-led buyers. Tried on six positions (measured on 2.13.0), the best bar was about PKR 5,000 for the
three dearer stores and the family store, 2,500 or less for the low-price store, and
free delivery for the home and hygiene specialist.

The fee is income only on accepted own-site parcels: a refused parcel pays nothing,
and the marketplace sets its own terms. It is taken off fulfilment cost in the P&L,
with its own line in the workbook. Strategy fit reads the shelf price without it.

*The fee, its weight, the spread of baskets and the top-up shares are assumptions.*

---

## Mechanism 13 — Shopper budgets (engine 2.14.0)

*Applies only to games on the positioning rules (`positioning_rules`).* In every
other game an order holds the usual items whatever the range.

**The rule.** Shoppers come to a category with a budget, not a shopping list. A
store that carries only the dearer products of a category sells fewer items in each
order there. One that carries only the cheaper products sells more. At catalogue
prices the order is worth about the same either way. A wider range still wins,
because more shoppers choose the store (mechanism 8).

```
items per order in a category = the category's usual items
    x (average catalogue price of the whole category
       / average catalogue price of the products carried) ^ shopper_budget
```

Averages are weighted by how much of each product the market buys.
`shopper_budget` is 1.0: a full budget. At 0 every store sells the usual items.

| Range | Average price, whole category | Average price, carried | Items per order |
|---|---|---|---|
| Homecare: laundry liquid only | PKR 916 | PKR 1,490 | 0.61 of usual |
| Homecare: all but laundry liquid | PKR 916 | PKR 597 | 1.53 of usual |
| Skincare: all but serum | PKR 1,516 | PKR 1,221 | 1.24 of usual |
| Skincare: all but facewash | PKR 1,516 | PKR 1,741 | 0.87 of usual |
| Any category, full range | | | 1.00 |

**What was wrong before.** Every order held the same number of items whatever they
cost. Leaving out cheap products made every order richer and cost the store little.

**Details**

- Only catalogue prices count. What the store charges is judged once, by
  mechanisms 9 and 12.
- An added product counts from the month it goes on sale. A dropped one stops
  counting at once. A product that is out of stock still counts: running out of a
  cheap line does not raise the items in an order, it loses those sales.
- For the month the range changes, the stock check and the free-delivery bar still
  read last month's items per order, as they do for the mix of categories.
- Opening stock, launch orders, first listings and automatic orders follow the rule.
- The size of the market does not. M9 averages baskets without the budget, so
  shoppers spend the same rupees whatever ranges the stores choose. Report MR-01
  shows the items for a store with the full range.
- Packs, the free-delivery bar and recommendations add to the order as before.
- Campaigns and a store's customer mix can still tilt the items in an order toward
  dearer products. That gap is small and was left.

*The strength, and that shoppers hold a budget by category, are assumptions.*

---

## Mechanism 14 — Price memory (engine 2.15.0)

*Applies only to games on the positioning rules (`positioning_rules`).*

**The rule.** Customers know roughly what a store like yours should charge. Go above
that fair price and few leave at first. Each month the store stays above it, more
notice and go elsewhere, and they remember for a year. A premium the store has earned
costs nothing. A very large jump is noticed at once.

**The fair price**, against the catalogue price, is at least half what the store is
worth and at most half what similar stores charge.

| Quality tier | Unproven brand | Fully earned standing |
|---|---|---|
| Economy | -5% | -5% |
| Standard | 0% | +10% |
| Premium | 0% | +40% |

- The premium starts at a standing of 30% and is complete at 85%.
- Every other seller counts as similar by how close its standing is
  (`price_peer_similarity`, 0.15), and counts 0.4 as much if its quality tier is
  different. AI rivals count as standard. With no similar store, worth alone decides.
- Quality left on automatic uses the tier nearest to what the store sources.

**What a gap costs.** The price is net of discounts. Each category is judged on its
own and the gaps are averaged by rupees, so a cheap category cannot hide a dear one.

```
gap          = average over categories of max(0, ln(price / fair price))
slow part    = min(gap, 0.14)
memory       = sum of the last 12 months' slow parts / 12
share kept   = exp(-6 x memory - 4 x (gap - slow part))
```

The other price terms (mechanism 9) read the price without its slow part, so nobody is
charged twice for it. The share kept applies once to each of the store's draw on new
shoppers, its repeat orders and its conversion rate. Marketplace orders carry it through
the last two. The extra sales a low price brings still follow the real price. Delivery
fees stay out of the gap: shoppers react to them at once (mechanism 12).

**What it was fitted to.** One store 10% above seven similar, well-run stores that
themselves charge 10% over the catalogue:

| Month | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | Year |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Orders lost | 4% | 9% | 14% | 18% | 23% | 23% | 25% | 32% | 38% | 42% | 45% | 48% | 28% |

(Averages of 16 games.) *The target is the instructor's estimate, not data: about 5% in
the first months, 40-50% in the end, 20-30% over the year.* The store also earns PKR 3.7M
less over the year. On 2.14.0 it lost 6% of its orders and earned 7.7M more. At 20% above
it loses 33% in month 1 and 50% over the year.

**Cutting the price** stops the loss growing but does not undo it: a month above the
fair price is forgotten a year later.

**Raising prices late** still pays a little, because the customers leave after the game
has ended. A 10% rise earned PKR 0.5M from month 7, 1.2M from month 10 and 0.6M in month
12 alone. In month 12 alone, +30% lost 0.3M and +50% lost 1.7M. The score does not
correct for this.

**What teams see.** The report and the price grid show the fair price to the whole
percent, and the report says about how many orders the price cost. Neither splits the
fair price into its parts: what similar stores charge is sold in report MR-02.

**Known effects on balance.** In `tools/position_check.py` an earned premium at +50%
goes from PKR 11.2M EBITDA a year on 2.14.0 to -5.9M, and a well-run mainstream store at
+10% from 0.5M to -3.3M. A premium at +30% still makes 4.8M. These are 2.15.0 figures. In
games with the 2.16.0 repairs the three are -3.7M, about zero and 6.2M.

*The fair premiums (+10% and +40%), the weight of similar stores, the year of memory and
the 0.14 limit are assumptions.*
