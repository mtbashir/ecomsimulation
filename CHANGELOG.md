# Changelog

Every change to the simulation since the specification and the web app were
first published, newest first, with the commit that made it. Rules that change
how a month is played are switched **per game**: a new game starts on all of
them, and a game already trading when a rule arrived (the Fall-2026 cohort)
keeps the old behaviour until the instructor switches it on from a month not
yet run. *Applies to* says which. `docs/04-configurability.md` lists the
switches; `docs/01-decision-list.md` is the decision list as built.

---

## Engine 2.16.0 — 2027-01-02 (branch `modular-sim`)

*Applies to:* games set up from now on (`engine_repairs`). A game already trading keeps
the accounts and defaults it was played on, and its results do not change.

- **Every unit shipped is accounted for once.** It is kept by a customer, goes back on
  the shelf, or is written off at the cost it was shipped at.
  - Customer returns that can be resold (78%) now go back on the shelf the next month.
    Before, their cost was credited but the units never came back.
  - The 8% of refused and failed units lost on the way is now written off. Before, it was
    never charged.
  - Refused, failed and returned units are counted from what was shipped, product by
    product, not from a typical basket.
- **The prepaid discount comes off once.** Before, it was taken from the order value and
  again in the profit statement.
- **A refused or failed parcel pays two courier trips**, out and back. Before, it paid three.
- **Written-off stock takes no cash.** It was paid for when it was bought. Lifetime value
  no longer subtracts it twice.
- **Set-up choices hold.** Cash on delivery, the payment gateway and the service team
  chosen at set-up run from month 1 until the team changes them. Before, they went back to
  the defaults. If the instructor closes one of these three, a team that did a set-up keeps
  its last setting. Every other closed lever still runs on its default.
- **Set-up headcount is checked**: a whole number from 0 to 50 in each role, and a blank
  box means the default. Number fields are checked more strictly.
- **Service team (10.1)** is a whole number from 0 to 500, in every game. In new games 0
  means nobody; an older game still keeps last month's team.
- The set-up projection uses the same costs and rules as month 1, so it is a little lower.
- The report and workbook name the new lines. The coach says that the refusal rate is a
  share of cash-on-delivery orders (in every game: the words were wrong).
- **The accounting repairs raise profit.** Six well-run test stores, six games each: net
  profit for the year goes up by PKR 1.8M to 4.1M a store, and closing cash less loans by
  6.2M to 9.6M. Most of it is the discount and the extra courier trip, which were charged
  too often. The cash also comes from returns going back on the shelf. Nothing has been
  re-tuned.
- **Six events now do what the event library says.** Before, they changed nothing or only cash.
  - EV-01 and EV-04 make ads dearer: 18% in Ramadan, and about 30% in the two months
    from month 6 at the usual budgets, more if the class spends more.
  - EV-02: the large rival's price cut draws price-led shoppers to it. It does not change
    the market price your own price is judged against.
  - EV-09: the weaker rupee raises the cost of goods as the dearer stock sells. Before, only
    cash felt it. Stock bought earlier keeps its old cost, and so does a parcel that comes
    back. The shelf carries the average over its units.
  - EV-20 and EV-22 hit one payment gateway and one ad channel, drawn at random. Only the
    teams using it feel it.
- **Over-promising now costs repeat orders and brand.** Repeat orders fall two months later
  and brand wears faster the month after. Before, the lost repeat orders came back as new
  customers, and each month's penalty wiped out part of the last one's.
- **The customer ledger and the market count the same repeat orders.** An order lost to a
  price customers remember, or to over-promising, is never booked as a new customer.
  Before, the two could differ, so new customers, repeat share and lifetime value were off.
  It matters most to dear stores: a proven one 50% above the market now loses PKR 3.7M a
  year, not 5.3M, and scores 61.4, not 59.6.
- **Being better than people think no longer costs visits.**
- **Studies report what they say they do.**
  - Attribution (MR-12) compares the month with the same month without ads.
  - Segments (MR-06) shows the prices each segment accepts.
  - Marketplace ranking (MR-13) shows your share of its visitors and your rank.
  - Delivery (MR-15) sits beside the rate your couriers state.
  - Return reasons (MR-16) splits the return rate into three causes.
  - MR-18 and MR-20 are no longer sold, because no decision in the game uses them.
- **All of 2.16.0 together**, on the same six test stores and games: net profit for the year
  goes up by PKR 1.6M to 5.1M a store, and closing cash less loans by 6.3M to 11.1M. The
  repaired events on their own take 0.7M to 2.9M off profit.
- **Students read what the engine does.** Decision help, the handbook, the set-up form, the
  playbook, the scoring guide, the studies and the briefing are corrected. Text that differs
  between old and new games follows the game's own rules. Events are shown by name.
- **Known:** with the repairs on, `validate.py` I12 (event neutrality) fails: events move the
  average score by 11.4 points against a limit of 8. The order of the teams hardly changes
  (rank correlation 0.99). The limit and the event strength are unchanged (`docs/13`).

## Engine 2.15.0 — 2027-01-01 (branch `modular-sim`)

*Applies to:* games on the positioning rules. New games have it from month 1. A game
already running on those rules picks it up from its next month, with nothing remembered
from before.

- **Customers remember a price above the fair one** (`positioning.judge_prices`, docs/03
  mechanism 14). A fair price depends on quality, brand standing and what similar stores
  charge. Above it few leave at first, more leave each month, and they remember for a
  year. A very large jump is noticed at once.
- Before, a well-run store 10% above seven similar ones lost about 6% of its orders in a
  year and earned PKR 7.7M more. Now it loses about 28% (4% in month 1, 48% in month 12)
  and earns 3.7M less. The target is the instructor's estimate; the fair premiums are
  assumptions.
- The report, the price grid (1.1), the handbook (1.1, 1.5), the debrief, the KPI sheet,
  the allocation workbook and report MR-02 show it, in games with the rule only.
- `price_memory_strength` 0 turns it off: a game then plays exactly as on 2.14.0.
- The re-run workbook uses the rule, because it plays on the positioning rules.
- Known: two checks in `tools/position_check.py` that passed on 2.14.0 now fail. A
  well-run mainstream store at +10% loses PKR 3.3M a year (made 0.5M), and an earned
  premium at +30% scores 76.1, more than 1.25 times the median of 57.0. An earned premium
  at +50% loses 5.9M (made 11.2M). "An ordinary one loses a little, not a lot" passes
  again. Nothing has been re-tuned.
- Checked: one dear category among cheap ones gains at most PKR 0.7M a year, and
  switching between high and low prices loses money. `market_lift` does not fix the two
  failed checks.
- Known: raising prices in the last months still pays a little, up to about PKR 1.2M for
  +10% from month 10, because customers leave after the game ends.

## Engine 2.14.0 — 2027-01-01 (branch `modular-sim`)

*Applies to:* games on the positioning rules. New games have it from month 1. A game
already running on those rules from 2.13.0 picks it up from its next month.

- **Shoppers bring a budget to each category** (`mix.store_basket`, docs/03
  mechanism 13). A store with only the dearer products of a category sells fewer
  items per order there; one with only the cheaper products sells more. At catalogue
  prices the order is worth about the same.
- Before, every order held the same number of items whatever they cost, so leaving
  out cheap products made every order richer.
- Opening stock, launch orders, first listings and the free-delivery bar follow the
  rule. The size of the market and report MR-01 do not.
- The strength is `shopper_budget`, 1.0, an assumption. At 0 a game plays exactly as
  on 2.13.0.
- The set-up page, the handbook (1.1, 1.3), MR-01 and the workbook explain it. The
  debrief's stock warning reads the units shoppers wanted, not a fixed basket.
- The re-run workbook uses the rule, because it plays on the positioning rules.
- Found later (2 January 2027): the home and hygiene store can reach the top two. Sold as
  premium quality with a facewash and a shampoo beside its home range, it did so in 24 of
  34 mixed games on 2.15.0. With home and hygiene goods only, it did in 1 of 10. No rule changed.
- Known: one more check in `tools/position_check.py` fails, "an ordinary one loses a
  little, not a lot": PKR -5.6M a year against a bound of -5M (-0.4M on 2.13.0). The
  scripted stores' only homecare product is laundry liquid, so they sell about 9%
  fewer items per order at the same delivery cost. Re-tuning waits for the price rule.

## Engine 2.13.0 — 2027-01-01 (branch `modular-sim`)

*Applies to:* new games on the positioning rules.

- **Delivery is paid for, and the free-delivery bar is a real choice** (2.4,
  `delivery.py`, docs/03 mechanism 12). Orders under the bar pay PKR 200, which the
  store keeps and shoppers count as part of the price. The bar is judged against the
  store's own typical basket.
- Before, a PKR 4,500 bar gave every store PKR 2.5M to 3.9M a year for nothing.
- Stores are richer: well-run ones make about PKR 4M a year more than at their old
  bars, and about 1M more than the old rule gave at its best bar. `market_lift` is
  unchanged.
- The report and the workbook show the fees collected.
- `tools/position_check.py`: the low-cost store now sets a PKR 1,500 bar. On the
  default 2,500 its small baskets paid the fee and it sold fewer orders than an
  ordinary store. All thirteen invariants give the same verdicts as before (I7 fails).
- Known: a deep discounter goes insolvent less often (6% of games in the check, was 69%).

## Engine 2.12.0 — 2026-12-24 (branch `modular-sim`)

*Applies to:* new games (`profit_scoring`).

- **The scorecard no longer favours expensive brands** (docs/08). New measures:
  profit after overheads in rupees, share held, repeat orders allowing for the kind
  of buyer, loan owed, months in profit. Gone: EBITDA margin, share gained, runway,
  cash generated. Pillar weights are the same.
- The scoring guide, handbook, playbook and coach describe the card in force.
- Known: "research pays" (I7) now fails by 0.9 points. MR-01 costs PKR 150,000
  and the card counts rupees; the scripted buyer uses only its season forecast.

## Engine 2.11.0 — 2026-12-24 (branch `modular-sim`)

*Applies to:* new games on the positioning rules.

- **Overheads are a choice** (decision 10.5, `operating.py`): lean, standard or
  full service sets payroll and warehouse cost and the service customers meet. A
  change starts the next month and costs PKR 400,000. It replaces the automatic
  no-frills saving of 2.9.0.
- **Service is the fifth part of brand standing**, so a premium price on lean
  overheads loses the standing that justified it.
- **Strategy fit** takes 3 of the 8 points for decisions taken, and the report
  says which piece is out of step with the price.
- **The market is 15% bigger** (`market_lift`): an ordinary mainstream store had
  been losing about PKR 6M a year.
- **Known: "research pays" (I7) is a coin toss on these rules.** At PKR 150,000 the
  MR-01 season forecast about pays for itself (-0.14 points in 200 games, noise
  about 0.6 in 60). The scripted buyer ignores the category sizes in the report.
- `tools/position_check.py` charges packaging, 3PL and quality tier as real games
  do. It had left out packaging and 3PL.

## Engine 2.10.0 — 2026-12-24 (branch `modular-sim`)

*Applies to:* new games on the positioning rules.

- **The cheapest supplier is no longer free money** (M5, `supplier_quality_pull`):
  Supplier A's worse stock cost about one point of quality in a hundred, so 12%
  off every unit had no downside. It now takes 12 points off quality.
- The supplier table on the decisions form shows each supplier's quality.
- A no-frills shop saves up to 45% of payroll and warehouse (was 35%), so a
  well-run affordable store still makes a small profit.

## Engine 2.9.0 — 2026-12-24 (branch `modular-sim`)

*Applies to:* new games on the positioning rules.

- **A low price brings its buyers whatever the brand** (M8): 10% under the market
  turns 21% more visitors into buyers (was at most 11%, and a weak brand could
  cancel it).
- **A low-cost operation can be earned** (`lowcost.py`, docs/03 mechanism 10):
  large regular orders take up to 12% off stock; economy quality with basic
  packaging saves up to 35% of payroll and warehouse. Before, a store that sold
  for less paid the same as everyone else and could not make a profit.
- The report's stock table states both savings and next month's discount.
- `tools/position_check.py` plays affordable twice, with and without low costs.

## Engine 2.8.0 — 2026-12-24 (branch `modular-sim`)

*Applies to:* new games.

- **Positioning recalibrated on the Fall-2026 class.** 2.7.0 was tuned on
  scripted teams that spend far more on their brand than students do: replaying
  the class halved its orders. Full marks for brand spending are now PKR
  250,000 a month (was 500,000); a weak brand is no longer penalised a second
  time in conversion; AI rivals hold less standing.
- **Profit scoring** (`docs/08`): rupees earned and profitable orders count
  beside margins; a team that stops trading keeps only the share of its score
  for months it traded; one that ends insolvent scores at most 50.
- **Impossible stock orders are refused**: over 50,000 units of a product, or
  1,000,000 in all. A Fall-2026 team ordered 50,000,000 units.
- The test team that buys MR-01 stocks up before a peak and trims ads in quiet
  months, instead of spending into the peak, when the positioning rules are on.

## Engine 2.7.0 — 2026-12-24

### Price judged against what the brand has earned (M7, M8)

*Applies to:* new games (`positioning_rules`) on version 2. The current site has
the code for the re-run workbook only: its games stay on the earlier rules
(`db.POSITIONING_FOR_NEW_GAMES`).

- **Before:** a high price was penalised four times, whoever was buying and
  whatever the brand had done to deserve it.
- **Now:** quality, creatives, brand spending and delivery build a brand's
  standing over about four months, and standing sets the price each segment
  accepts, up to +60%. See `docs/03`, mechanism 9.
- Shoppers a store cannot serve now choose again by the same rules. They used
  to go to whichever store had visitors to spare, whatever it charged.
- Brand standing appears in the team report and workbook.
- The re-run workbook (Games page) uses these rules, and shows each team's
  standing, price against the market and set-up choices.
- New: `tools/position_check.py`.

## Engine 2.6.1 — 2026-12-23

- **MR-01 costs PKR 150,000** (75,000 at set-up), up from 40,000. It reads three
  months ahead, so it pays when bought every third month (+0.3 to +0.5 points
  in the paired check) and loses when bought every month (-0.2 to -0.4). A game
  that began before 2.6.0 keeps the price its teams paid.
- The suite's selective buyer now buys MR-01 every third month and keeps using
  the last reading. All thirteen invariants pass with pools on and off.
- **Re-run on category rules** (Games page, for this game and past ones):
  plays a game again with its teams' own decisions, each category as its own
  market, and compares the two in a workbook. The same decisions are also
  played on the old shared market as a control. The game is never written to.

## Engine 2.6.0 — 2026-12-23

### Category sizes are sold as research (MR-01, set-up)

*Applies to:* the category table, to games on category pools. Paid set-up
research, to new games and games not yet started (`setup_research`); a game
already trading keeps its cash and has nothing added.

- **MR-01 Category Demand & Seasonality** now reports each category's orders,
  items per order, worth and share of the market, within its 8% band. Its menu
  entry promised category size; only the seasonal index was ever delivered.
  The figures are the orders M7 opens to every store and rival, valued at
  catalogue prices; repeat orders come on top.
- **Set-up research works.** Ticking a study at set-up was never charged and
  never delivered, while the desk showed it as spent. It now has its own Buy
  button, is paid from opening cash at half price, is readable on the set-up
  page at once and on the research desk afterwards, and cannot be returned.
- **The set-up page no longer gives sizes away.** Each product's demand hint is
  its share of its own category, not of the whole market.
- **Fixed from 2.4.0: New game.** A game created over a trading one kept that
  game's "no category markets" setting. New games now start on it, and a game
  created with the fault is put right if it has not started.

## Engine 2.5.0 — 2026-12-23

### Category markets: size, baskets and price (M7, M8, M9)

*Applies to:* games on category pools (new games from month 1, or a running
game from the month the instructor picks). Games without pools give results
identical to 2.3.0.

- **Market size.** Homecare is worth half of personal care in rupees
  (`homecare_market_ratio`, instructor's estimate); it was 14% of orders.
- **Baskets.** Homecare and hygiene orders hold 1.5x the items of the others
  (about 3 against 2), an assumption to calibrate. The market average stays 2.4.
- **Price.** Shoppers leave faster with each point a store's net price sits
  above the rest of the market (`price_drop_curve`); at +50% orders fall 83%.
  Before, profit kept rising to +75%. Repeat customers, who ignored price in
  the share step, now respond to it.
- **Fixed from 2.4.0:** opening stock, launch orders, first listings and the
  loan estimate were split by catalogue weights, not market sizes; the set-up
  page's demand shares and the launch preview ignored category pools.
- `tools/category_check.py` now tests only ranges founding allows. The 2.4.0
  note that low-price ranges score "about half" came from ranges no team can
  choose; for real ranges it was 61%, and is now 79%.
- All thirteen invariants pass with pools on and off.

## Engine 2.4.0 — 2026-12-22

### Category demand pools (M7, M9)

*Applies to:* new games from month 1. A game already trading keeps one shared
pool unless the instructor switches it on (admin, *Demand by category*) from a
month not yet run; months already played stay as they were.

- **Before:** every shopper was in one pool. A store's order count did not
  depend on which categories it sold; category choice only changed what each
  order was worth.
- **Now:** each category is its own pool, sized by its products' catalogue
  weights (skincare 34%, haircare 24%, hygiene 24%, homecare 14%, baby 4% of
  the market's orders). A store competes only in the categories it sells, and
  pulls in proportion to the share of the category's range it carries, raised
  to `category_depth_exponent` (0.5). Incumbents compete in every category, so
  a category no team sells goes to them.
- The basket follows: new customers' orders go to the products of the
  category they came for; repeat customers buy across the range as before.
- Engine-only runs follow the new `category_pools` parameter (off by
  default); `python validate.py --set category_pools=1` runs the balance
  suite on pools. All thirteen invariants pass both ways, and with pools off
  the results are identical to engine 2.3.0.
- `tools/category_check.py`: plays games where teams differ only in range.
  It shows a balance gap that predates pools: low-price ranges (hygiene,
  homecare, baby) score about half of skincare ranges, with or without pools,
  because each order is worth less while fixed costs are not. Not yet fixed.
- `tests/test_category_pools.py`.
## Modular simulation, step 2 — 2026-12-20 (branch `modular-sim`)

Applies to the modular site only (`bizsim`); the live site is unchanged.

- Every decision now carries a business function and a depth (core,
  detailed, specialist) - `decisions.TAGS`.
- `ecomsim/learning_modules.py`: a module registry. The four presets are the
  e-commerce modules with identical decision sets; `strategy` is new (every
  function at core level, 12 decisions).
- The resolver and the handbook's "in this game" flag read the module.
- `tests/test_modules.py`; `docs/19-modules.md`. All 512 existing tests and
  the thirteen invariants give the same results.

## Engine 2.3.0 — 2026-10-25

### Documentation brought up to date with the engine

- `README.md` rewritten for the system as it now stands; this changelog added.
- `docs/01-decision-list.md`: the decision list **as built** - all 38 decisions
  with input, opening month, presets, default, what each does and where it is
  offered - generated from the engine's registry by `tools/doc_tables.py`, with
  notes on the levers that need more than a line and a map of what became of
  each field in the original 56-field design.
- `docs/08-scoring.md`: the published scorecard and the runway band generated
  from `scoring.SCORECARD` (several anchors in the old tables had drifted from
  what the engine scores); decision quality as built; administration rules;
  shared ranks.
- `tests/test_docs.py` fails whenever the generated tables and the engine
  disagree, and checks this file names the engine version.
- `docs/03` mechanisms 5-7 (working capital, the cost of stock, channels);
  `docs/07` *As built* notes under every module that changed; `docs/04`
  per-game rules and instructor controls; `docs/10` scored points corrected and
  the new metrics; `docs/11` the thirteenth invariant; `docs/00`, `05`, `14`,
  `15` and `QUICKSTART.md` updated; `docs/17-instructor-guide.md` added.
- Decision help corrected on the form: 1.1 no longer says range changes are
  not modelled; 3.6 says partners bring visitors.

The engine version moves to 2.3.0 for the engine changes since 2.2.0 below.

### 2026-11-01 — how the market's orders were shared, month by month

- The console gains *How this month's orders were shared*: the market (size,
  average order, contested orders, what the AI competitors and the teams won,
  repeat orders, orders served and demand lost), each team's orders from
  contested and repeat demand through traffic and stock capacity to what bound,
  and the decisions that ran beside the scores the engine read.
- *Download order allocation (.xlsx)* on the Overview and in that section: every
  month to the one chosen - the market by month; orders by team and segment;
  each team's six scores, utility, founding focus and share by segment; visitors
  and conversion factor by factor; and one sheet per team from the decisions
  that ran to the orders they won (`ecomsim/allocation.py`).
- Each month is rebuilt from the game saved at the end of the month before,
  set up as `process_round` set it up (the set-up is now one function both
  use), and checked against the month as recorded; nothing is saved. M7 and M8
  record what they read in the month's working data (`share_detail`,
  `cr_parts`, orders before and after demand is re-offered); no result or score
  changes. The check tells a month that matches on the store but not on the
  marketplace (rebuilt after the Fall-2026 game's month 3) from one that does
  not match at all, and the orders recorded at the time are shown beside the
  rebuilt ones. A refund for a withdrawn lever is paid in a rebuilt month only
  if it was paid in that month. *Applies to:* all games, live and past.

### 2026-10-27 — every page names a team by its number and its brand

- A team was shown three ways: its seat (team_01), the free-text team name it
  typed (often still "Team 1", or a nickname) and its brand. Every page now
  uses one name, the team number and the brand: **Team 1 · Tarz**
  (`ecomsim/naming.py`). That covers the instructor's console and leaderboard,
  results by round, debrief cards, submissions, setup and activity tables, the
  Strategy and Teams pages, past games, the team report, the Excel workbook
  (now `Team_1_Tarz_month_8.xlsx`, and so in the zip), the team's sidebar, home
  page, market share table, company page and rankings. A team with no brand is
  "Team 1".
- The free-text team name is no longer asked for on *How the game works* and
  is shown nowhere; a team names its company and its brand. A brand renamed
  there shows everywhere at once, past months included. Display only: no
  result or score changes. *Applies to:* all games, live and past.

### 2026-10-25 — questions from the course in the docs

- `docs/00-game-world.md` explains, step by step, how the market's orders are
  created each month (market size, segments, attractiveness, repeat demand,
  traffic and stock), with the Fall-2026 figures; the season index now lists all
  twelve months. `docs/07` M1 and M7 gain the calibration scale and the AI
  competitors.
- Each relevant doc ends with *Questions from the course*: the instructor's
  questions and their answers. `docs/18-questions.md` indexes them.
- `docs/00-game-world.md`: the market is one pool of orders, split only by
  customer segment - not by product or product category - and a worked example,
  from an engine run, of how an order reaches a team and is filled with its
  products (`tools/order_example.py`, checked by `tests/test_docs.py`).
- `docs/00-game-world.md`, *Stage 1 in detail*: how a team wins its orders in
  each segment - the six scores, the segment weights, the over-price penalty,
  the e^(2 × utility) share against every store and the AI competitors - with
  every number for team_01 and a 10%-discount comparison.

### 2026-10-25 — research and campaigns no longer go stale in a draft

- A draft the cash had refused kept its own copy of the team's market research
  (12.1) and campaigns (3.10), which are saved on the research desk and the
  campaigns page. A study cancelled on the desk therefore still showed as
  *1 study commissioned* on the form and was put back into every later save, so
  a month the study alone had pushed past the cash could never be submitted
  (MUSE, month 8). The form now takes research and campaigns as last saved by
  their own pages; when either page saves, a pending draft is checked again and
  submitted if it now fits. Saving the form also keeps *broad* campaigns, which
  it used to drop. *Applies to:* all games.

### 2026-10-22 — technology builds, dynamic pricing withdrawn, autosave

- **Failed builds are visible.** A build that did not work left no trace, so a
  team could pay for it twice. The team report has a *Technology projects*
  section (started, paid, building / live / failed), each AI decision on the
  form says what the team owns and what Yes would cost, and the console lists
  every team's builds and money lost on failures. `77537e8`, `5c0f15d`.
  *Applies to:* all games.
- **Dynamic pricing (11.3) withdrawn and refunded.** Nothing in the engine ever
  read it, so it cost PKR 3.8M plus PKR 300k a month for no effect. It is in no
  preset, never on the form, never built or charged; what each team paid -
  every build and the running cost of each month it was live - is refunded
  once, in cash, in the month after the withdrawal (Cash sheet line *Refund for
  a withdrawn technology lever*). `77537e8`. *Applies to:* all games.
- **Autosave.** Every change on the decision form is saved as it is made, through
  the same path and cash check as the Submit button; the line beside Submit
  says *Saved*, or why not. A change the month cannot pay for is kept as a
  draft, the form reopens with it and the admin page shows *changes not
  submitted*. `77537e8`. *Applies to:* all games.
- **A blank stock order buys what the month can pay for.** With *Stock to
  purchase* blank the engine orders to the cover target; the loan box and cash
  check now price that order exactly as M3 will place it (units and cost), it
  is elastic - it buys as far as cash and the approved loan go - and it never
  blocks a save. The form says how many units will be bought, or that the order
  falls below the supplier's minimum. `dab7aad`, `bf3a766`. *Applies to:* all
  games.

### 2026-10-20 — market size on the console

- A grid of every store's orders by product and customer segment (orders asked
  for: served plus lost to stock-outs), with the change on last month and each
  segment's share of a product; the same in sales value. Instructor only.
  `b0cf8a1`, `946a0d8`.

### 2026-10-18 — the cash limit, returns to the supplier, PKR 13M

- **Spending never runs past the cash.** Stock is bought on 45-day terms, so an
  order moved no cash when placed and a team could commit more than twice the
  credit limit. The form shows the month's cash balance and refuses a month
  whose stock, budgets, research and AI builds exceed cash plus the loan applied
  for; the engine caps the order and budgets as a backstop. `be21ec7`.
  *Applies to:* all games.
- **Return stock to the supplier (7.6).** Units product by product; the supplier
  keeps 50% of landed cost and refunds the rest in cash that month. Shown on the
  form beside each product's stock and cover, in the console and the handbook
  (beside the holding cost and ageing write-down). `68e9efc`, `bb39c2b`.
  *Applies to:* new games from month 1; a running game from the month the
  instructor picks.
- **Starting capital PKR 13M** for new games, so the default opening month fits
  without borrowing; a game already trading keeps PKR 12M. `199e1a8`.
- **Memo verdicts in the preview**: judge each board memo before the month runs.
  `44c493b`.
- Strategy page: changes on last month, stock rows, pinned team header.
  `585c3b9`.

### 2026-10-17 — full costs, working affiliates

- **Full costs.** Packaging (PKR 25 branded, PKR 70 premium a shipped order), the
  3PL (PKR 30 an order) and quality positioning (claiming a tier other than the
  one sourced costs or saves the difference) now cost what the decisions said.
  `50eda55`. *Applies to:* new games from month 1; a running game from the
  month the instructor picks.
- **Working affiliates (3.6).** Commission used to be charged on all revenue and
  bring nothing. Partners now bring visitors, more the higher the rate with
  diminishing returns; 30% would have come anyway; their customers churn about
  20% a month; commission is paid only on sales they track. `d3683da`.
  *Applies to:* as full costs.

### 2026-10-16 — working capital loans, the handbook by decision

- **Working capital loans as a decision (12.6, 12.7).** The credit line used to
  draw itself and was never repaid. The team now approves a loan each month
  against the need the form shows; short of money, the stock order is cut first,
  then marketing; bills owed are paid regardless (unplanned borrowing); cash
  above a month of fixed costs repays automatically and 12.7 repays more.
  `1fd5e1d`. *Applies to:* new games from month 1; the Fall-2026 game from
  month 5.
- **Handbook by decision.** Each decision card says how it moves the score and
  carries its live table; *How You Are Scored* lists the levers under every
  measure; a scoring playbook for the instructor; console cards show points by
  pillar against the best in the room. `b1c3f91`, `b50df0e`, `79eda12`,
  `8fab0f8`, `dc21330`, `4853074`, `3020e4b`.

### 2026-10-15 — like-for-like pricing, preview, strategy grid

- **Like-for-like pricing.** The price index compared rupees across different
  products, so premium homecare looked cheap beside serum. It now compares each
  shelf with the same products at catalogue price; conversion has no floor under
  its price response; past a segment's willingness to pay it pulls away. Category
  focus is read off the opening range. `e5c559b`, `bed9709`. *Applies to:* new
  games; a running game from the month the instructor picks (Price model card).
- **Preview** the next month on an in-memory copy without saving anything.
  `ad6c52a`.
- **Strategy grid**: every team's founding choices and month decisions side by
  side; Title Case across the app. `f698f5c`, `720570a`.
- The Excel workbook can be opened to teams month by month from the report grid.
  `435683f`.

### 2026-10-14 — report detail, every month's report, rankings

- The instructor ticks, per month, which report sections teams see (sales by
  product, who bought each product, stock by product, paid media by campaign),
  when rankings are published (from month 4 by default) and when the workbook
  is open. `d53d96b`.
- Every report links every earlier month's report.
- Rankings for teams once published: cumulative and each month on its own
  (`scoring.month_score`), with movement. `d53d96b`.
- Console: the cumulative leaderboard from month 1, *Results by round*, every
  round's console a click away; equal scores share a rank. `9e7a718`.

## Engine 2.2.0 — 2026-10-13 — the marketplace

- **Marketplace (4.1) built as designed** (`ecomsim/marketplace.py`): a pool of
  marketplace shoppers shared by rank (half price, half rating) with the other
  listed teams and the marketplace's own sellers; 10% of own-site orders move
  across; commission on marketplace orders only; payout after 15 days; a
  marketplace cohort that churns faster and is out of reach of CRM. It used to
  charge commission and bring nobody. Opens in month 5. `710dc6d`.
- **Decision windows reach the engine**: a lever the instructor closed runs on
  its default even if a team saved it earlier. `710dc6d`.
- Duplicate `mp_payout_days` parameter row removed. `040eee4`.

### 2026-10-11

- **Purchase orders costed like cost of goods** (`cogs_scale`): every unit bought
  had cost about 5.4% more in cash than the P&L charged. `e6ec3e0`.
  *Applies to:* new games.
- New Consulytics.ai logo, light and dark. `d97e169`.

## Engine 2.1.0 — 2026-10-10 — launch order, range changes, returns

- **Founded teams open with their own launch order** - a month of baseline
  demand for their own range at their own landed cost - instead of the
  going-concern pipeline, which delivered other products and debts for sales
  never made. *New game* also resets the rules to v2 from month 1. `9dff43b`.
  *Applies to:* new games.
- **Range changes (1.3)**: add or drop products from month 3; an added product
  is ordered at once; a dropped one's stock goes back less a 20% fee. `85a02fc`.
  *Applies to:* new games.
- **Off-range stock returned**: the admin page lists each team's stock of
  products outside its range and one button sends it back for a full refund the
  next month. `d5ea60c`.
- Stock and cash detail rebuilt for months recorded before the engine kept it;
  the Cash sheet opens with the set-up cash walk. `5d83b78`.

## Engine 2.0.0 — 2026-10-09 — rules v2

- **Rules v2** (the Fall-2026 game from month 3, new games from month 1):
  profitability marked against the best team in the room; decision quality from
  decisions taken (8) and a board memo the instructor has not rejected (2); a
  lever left alone keeps last month's setting. Months played before stay as
  published. The admin footer and console show the engine, build and rules.
  `925ab91`.
- Teams see decision quality described, not its arithmetic. `940b9e7`.
- **Stock by product** in the report; stock to purchase (7.1) as a total or
  product by product. `1502b0e`.

### 2026-10-03 to 2026-10-08

- **Website investment (5.1) improves the store**: it was charged and changed
  nothing; now each month's spend closes part of the gap to the tech stack's UX
  ceiling, landing the month after. `5f18f23`.
- **Bundles**: the pack price decides uptake and margin; the saving is what
  sells a pack, a pack dearer than three singles does nothing. `6313272`,
  `014aedd`, `4485ec1`.
- **Free-delivery threshold** is a trade-off: free on everything lifts
  conversion and shrinks baskets; a bar far above a typical basket loses small
  buyers; added items carry their cost. `df7bf32`.
- **Sales by product**: each team's product mix follows its customers, prices,
  campaigns, packs and stock, with gross margin and contribution per line that
  add up to the P&L; who bought each product. `da4807e`.
- **Funnel and stock** on the report and dashboard; paid media shares orders by
  channel intent; the marketing guide explains spend to sessions to orders.
  `d54f986`, `921992d`, `7ac5200`.
- **Results workbook**: every month as Excel with the KPIs as formulas;
  instructor only until opened to teams. `c992196`, `2b41f84`.
- **Console debrief**: one card per team with results and ranks, a strategy
  summary, what worked and what to raise, and campaigns; one published
  scorecard (`scoring.SCORECARD`) that the engine, briefing and handbook all
  read, and a *How You Are Scored* page. `530ace3`, `cc9236a`, `b34a7a9`,
  `eaf4616`.

## Course materials

Lecture deck generators and their engine test runs, following
`docs/16-lecture-decks.md`: Session 3 `496044f`; Session 4 `742c517`,
`0091d6a`, `cda48b8`, `7be732e`; Session 5 `afdf439`; Session 6 `040eee4`;
Sessions 7 and 8 `600ca02`; Session 9 `b8f191c`. Deck rules `806d2d9`,
`558f597`. Student KPI definitions PDF generator `8a15483`.

## Before 28 September 2026

The web app (team portal and instructor console) and its deployment
(`230fc33`, `45b10a1`, `05c4052`); research charged and delivered, the research
desk and commissioning studies (`88733a6`, `919a518`, `a1b6d8d`); invariants I7
and I11 closed (`7f2b534`); the LUMS course map (`58cb67d`); the campaign screen
(`ff77e27`); past games kept when a new cohort starts (`f749f9b`). The
calibration decisions behind them are in `docs/13-calibration-log.md`.
