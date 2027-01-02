"""The decision handbook, as students read it in the portal.

One entry per decision in the registry. The registry already carries each
lever's name, one-line help and typical range; this adds what a student needs
before pulling it: the trade-off, where the result shows up in the monthly
report, the mistake teams usually make, and which levers it works with.

It replaces docs/01-decision-list.md as the students' reference. That file is
a build specification written before the engine existed - several of its 56
fields were merged, reshaped or never built - and it was never meant to be
read by a class. tests/test_web.py fails if a decision ships without an entry
here, so the two cannot drift apart again.

Written to teach reasoning, not answers: nothing here says which choice wins,
and nothing reveals a scheduled event or who buys a product.
"""
from __future__ import annotations

GROUP_INTROS = {
    "G1": "What you sell, at what quality, and at what price. Every other decision "
          "multiplies against the margin set here.",
    "G2": "The price the customer actually pays, after discounts and delivery. "
          "Cheap to change, easy to get wrong, slow to undo in customers' minds.",
    "G3": "How customers find you. Paid media buys this month's visits; creative "
          "and brand decide what every later rupee is worth.",
    "G4": "Where you sell. Your own site keeps the customer; the marketplace lends "
          "you its shoppers for a fee.",
    "G5": "What happens once a visitor arrives. Conversion is where paid traffic "
          "either turns into orders or into cost.",
    "G6": "Customers you already have. The cheapest orders you will ever get come "
          "from people who bought before.",
    "G7": "Stock: what you buy, from whom, and how much you keep in reserve. Cash "
          "sits here more than anywhere else.",
    "G8": "Getting the order to the door. A more reliable courier costs more, and "
          "a failed delivery is a lost sale.",
    "G9": "How customers pay, and when the money reaches you. In Pakistan this "
          "decides your working capital as much as your conversion.",
    "G10": "What happens after the sale: questions, complaints, returns. It shows "
           "up in churn and ratings a month later.",
    "G11": "Technology you build. You pay in full when you start, wait for the "
           "build, and it may not work.",
    "G12": "Evidence and intent: what you pay to learn, and what you tell the "
           "board you are trying to do.",
}

ENTRIES = {
    "1.1": dict(
        does="Sets the price of every product you sell and where each one is "
             "sourced. Local stock arrives fast and costs more; imported stock is "
             "cheaper and takes longer; buying from both sits in between. The grid "
             "shows the margin on each line as you type.",
        tradeoff="Price against volume, line by line. What counts is the price "
                 "after your discount against what the rest of the market charges: "
                 "a little dearer loses a few shoppers, and each further step "
                 "loses more than the last. Sourcing is cost against lead "
                 "time - a cheaper line you cannot restock quickly is a line you "
                 "will run out of.",
        watch="Gross margin and conversion rate in the report, and Sales by "
              "product: which lines sold, what each earned after delivery and "
              "marketing, and who bought them. A line priced below the rest of "
              "your range takes a bigger share of the basket. The market price "
              "column in the grid tells you where you sit against the reference.",
        mistake="Cutting price on lines that barely sell. The grid weights the "
                "average by volume for a reason: a deep cut on a slow line moves "
                "nothing but the margin.",
        related=["1.5", "2.2", "1.2", "7.2"]),
    "1.5": dict(
        does="Where your catalogue sits on quality: economy, standard or premium. "
             "Higher tiers cost more to source and lift how customers rate you and "
             "how well visitors convert. On automatic, your product mix decides. "
             "Choosing premium is only a claim: customers accept a higher price once "
             "quality, creatives, brand spending, delivery and service have earned "
             "it, which takes about four months. The weakest of the five holds you "
             "back.",
        tradeoff="Perceived quality and conversion against cost of goods. It also "
                 "sets what price customers find believable.",
        watch="Rating, return rate and gross margin.",
        mistake="Claiming premium and pricing like economy. The market reads the "
                "mismatch as confusion, not a bargain.",
        related=["1.1", "7.4", "8.5"]),
    "1.3": dict(
        does="Adds products to your range or drops them, from month 3. An added "
             "product is ordered at once - a month of its expected sales, at your "
             "landed cost on normal supplier terms - and goes on sale when that "
             "stock lands, usually the next month. A dropped product comes off sale "
             "this month, and its stock goes back to the supplier for a refund "
             "less a restocking fee. The range stays between 12 and 18 products.",
        tradeoff="Breadth against focus. Each product added draws a little more of "
                 "every segment and fills a gap a customer segment cares about; "
                 "each one also needs its own stock, ties up cash and splits your "
                 "marketing. Dropping a weak line frees cash but costs the fee on "
                 "the stock you send back.",
        watch="Sales by product - each line's share of sales and contribution after "
              "marketing - and Stock by product, for stock that is not moving.",
        mistake="Adding a product because it is cheap to stock rather than because "
                "your customers buy it; or dropping a slow line and keeping the "
                "stock bought for it, which then cannot be sold.",
        related=["1.1", "7.1", "12.1"]),
    "1.2": dict(
        does="Offers three-packs of your own products at a pack price. Bundles lift "
             "average order value; the saving against three singles decides how "
             "many customers take the pack. No saving draws only a few convenience "
             "buyers, a pack dearer than three singles sells nothing, and only "
             "your three most attractive packs count.",
        tradeoff="Basket size against margin. Most pack buyers would have bought "
                 "the units anyway, so the saving is given away on all of them, "
                 "not just on the extra units the pack adds. A small saving earns "
                 "most; past about 12% the pack loses money.",
        watch="Average order value (AOV), gross margin, and each packed line in "
              "Sales by product - its share of units sold in 3-packs and its "
              "contribution.",
        mistake="Discounting the pack so hard that a bigger basket earns less than "
                "the single order it replaced - or pricing it at three singles and "
                "wondering why nobody takes it.",
        related=["1.1", "2.4"]),
    "2.2": dict(
        does="An average discount across the whole site. Every point buys volume "
             "and costs margin on every order - including orders you would have "
             "had anyway.",
        tradeoff="Volume now against margin now and customer quality later. Past "
                 "about 25%, the customers you win are deal-driven and leave as "
                 "soon as the deal does.",
        watch="Discount rate, contribution margin, repeat order share.",
        mistake="Using discount to fix a traffic or conversion problem. It hides "
                "the problem and makes it more expensive.",
        related=["1.1", "2.4", "6.1"]),
    "2.4": dict(
        does="The cart value above which delivery is free. Enter 0 for free "
             "delivery on everything. In games that charge for delivery, smaller "
             "orders pay a fee, which you keep.",
        tradeoff="A bar a little above your own typical basket makes customers add "
                 "items to reach it. The higher it goes, the more of them pay for "
                 "delivery, and shoppers mind that more than the same rupees on the "
                 "price. Price-led buyers mind most. Free delivery on everything "
                 "wins orders, but nobody adds items to reach it.",
        watch="AOV, conversion rate and contribution per order.",
        mistake="Copying another store's bar. What matters is how it compares with "
                "your own average order, and who your buyers are.",
        related=["1.2", "8.3"]),
    "3.1": dict(
        does="Monthly spend on Facebook and Instagram. The largest audience and "
             "your main source of new customers.",
        tradeoff="Returns diminish as you spend more, and every team spending on "
                 "Meta pushes its cost up for everyone.",
        watch="The paid media table in the report: CPM, CVR, CAC and ROAS for "
              "Meta. New customers and CAC on the dashboard.",
        mistake="Doubling spend to double orders. The curve bends; the second "
                "half-million buys much less than the first.",
        related=["3.10", "3.8", "3.9", "3.2", "3.4"],
        guide="marketing"),
    "3.2": dict(
        does="Monthly spend on Google Search ads. Reaches people already searching "
             "for what you sell.",
        tradeoff="The best intent there is, from a pool that runs out: beyond a "
                 "point, extra spend buys very little.",
        watch="Google Search rows in the paid media table; its CVR is usually the "
              "highest and its volume the lowest.",
        mistake="Treating it as a volume channel. It harvests demand; it does not "
                "create it.",
        related=["3.10", "3.1", "3.9"],
        guide="marketing"),
    "3.4": dict(
        does="Monthly spend on TikTok. The youngest audience and the cheapest "
             "attention.",
        tradeoff="Cheap reach, low intent. It depends on creative more than any "
                 "other channel.",
        watch="TikTok's CTR and CVR against Meta's in the paid media table.",
        mistake="Judging it on CPM. Cheap impressions from people who do not buy "
                "your products are the most expensive traffic there is.",
        related=["3.10", "3.8", "3.1"],
        guide="marketing"),
    "3.8": dict(
        does="Shoots, video and copywriting. Builds a creative quality score that "
             "raises what every rupee of paid media returns, most of all on "
             "TikTok.",
        tradeoff="It buys no traffic by itself, and the quality it builds decays "
                 "each month you stop.",
        watch="Creative quality on your dashboard; CTR across channels.",
        mistake="Cutting it first when cash is tight. The report looks fine for a "
                "month or two, then every channel gets more expensive at once.",
        related=["3.1", "3.4", "11.5"],
        guide="marketing"),
    "3.9": dict(
        does="Awareness advertising with no direct response. Builds brand equity, "
             "which brings visits you do not pay for.",
        tradeoff="Pays back slowly: most of this month's effect lands over the "
                 "next two months, and it fades if you stop.",
        watch="Brand equity and organic sessions over several months, not one.",
        mistake="Judging it in the month you spend it. Teams that cut it look best "
                "early and worst by the second half.",
        related=["3.1", "3.8"]),
    "3.10": dict(
        does="Splits each ad budget into up to three campaigns and aims each one: "
             "which products, and to whom - age, gender, cities, interests, "
             "language, format, objective. On Google, keyword type and match. Can "
             "run campaigns 1 and 2 as an A/B test.",
        tradeoff="Sharper aim concentrates spend on likely buyers and shrinks the "
                 "audience; too small an audience for its budget gets tired and "
                 "expensive. Broad targeting is always the safe baseline.",
        watch="The paid media table: every campaign's CPM, CTR, CPC, CVR, ROAS, "
              "CAC, how much harder it worked than broad, and findings on what it "
              "missed.",
        mistake="One campaign for every product. Products bought by different "
                "people need different audiences.",
        related=["3.1", "3.2", "3.4"],
        guide="marketing"),
    "3.6": dict(
        does="Commission paid to affiliates and influencers on the sales they refer.",
        tradeoff="Costs nothing when nothing sells, but it is paid on every "
                 "referred order - including some that would have come to you "
                 "anyway.",
        watch="Contribution margin, and the marketing line of the P&L.",
        mistake="A high rate on a thin-margin range. The referred orders can lose "
                "money one by one.",
        related=["3.1", "1.1"]),
    "7.6": dict(
        does="Sends stock you cannot sell back to the supplier, product by product. "
             "The supplier keeps half of what it cost you; the other half comes back "
             "in cash this month.",
        tradeoff="Half the cost back now, against holding it: stock on the shelf costs "
                 "about 2% of its value a month, and cover beyond six months is written "
                 "down 10% a month - but it might still sell.",
        watch="Cash, weeks of cover by product, and the restocking fee in the P&L.",
        mistake="Returning stock that would have sold within a few months, or buying "
                "too much again the same month.",
        related=["7.1", "7.5", "1.3"]),
    "4.1": dict(
        does="Lists your range on the marketplace, from month 5. Its shoppers - who "
             "would never find your own site - are shared between the sellers "
             "listed there, ranked by price and rating, and every other seller on "
             "the marketplace competes for them too, so the more of your rivals "
             "list, the smaller your slice. Some of your own buyers will find you "
             "there instead and pay through the marketplace.",
        tradeoff="Extra orders against a commission on every marketplace order, a "
                 "payout that arrives about two weeks later, and customers who "
                 "belong to the marketplace: they come back less often, leave "
                 "sooner, your CRM cannot reach them, and they buy again only while "
                 "you stay listed. Marketplace orders sell from the same stock.",
        watch="Marketplace orders and their share of the month, commission, "
              "contribution margin, stock cover and cash.",
        mistake="Listing while discounting: the commission lands on top of the "
                "discount. Or counting marketplace revenue as if it were own-site "
                "revenue - the commission comes off the top, and the customer is "
                "not yours to keep.",
        related=["1.1", "7.1", "6.1"]),
    "5.1": dict(
        does="Site speed, search, product pages and checkout. Builds a UX score "
             "that lifts conversion and organic traffic.",
        tradeoff="The improvement lands the month after you spend, and it lifts "
                 "only the traffic you already have.",
        watch="Conversion rate the following month.",
        mistake="Spending on traffic while visitors bounce. Fix the store before "
                "paying to fill it.",
        related=["3.1", "11.1"]),
    "6.1": dict(
        does="SMS, WhatsApp, email and loyalty for existing customers. Cuts churn "
             "and lifts repeat purchase.",
        tradeoff="Returns flatten as you spend more, and it only works on customers "
                 "you already have.",
        watch="Repeat order share, active customers and LTV.",
        mistake="Starving it while buying new customers. Every customer who leaves "
                "has to be bought again at full CAC.",
        related=["8.5", "10.1", "2.2"]),
    "7.2": dict(
        does="Chooses who makes your stock. Suppliers differ in cost, quality, lead "
             "time and minimum order size. The cheapest makes a visibly worse "
             "product: more comes back and ratings slip. Spending on quality "
             "checks wins part of it back.",
        tradeoff="Cheap stock arrives slowly in large batches, tying up cash and "
                 "leaving you exposed if anything disrupts supply. Fast stock costs "
                 "more per unit.",
        watch="Gross margin, in-stock rate and inventory on the dashboard.",
        mistake="Choosing on unit cost alone. The cheapest supplier is only cheapest "
                "if nothing goes wrong.",
        related=["7.5", "7.1", "1.1"]),
    "7.1": dict(
        does="How many units to buy this month, in total or product by product. "
             "A total - or a blank, which orders to your safety-stock target - is "
             "split across your products by last month's sales, topping up the "
             "lines that ran short first. Product by product, you name the units "
             "for each line and a line you leave blank gets none; an order below "
             "the supplier's minimum is scaled up to it, every line in proportion. "
             "Each line's closing stock and weeks of cover sit beside it on the form. "
             "Large regular orders earn a supplier discount: from 300 units per "
             "product a month up to 12% off at 1,100, averaged over three months. A "
             "month without an order cuts it.",
        tradeoff="Too little and a good month sells out; too much and cash sits in "
                 "the warehouse.",
        watch="In-stock rate, lost sales to stock-outs, weeks of cover, cash.",
        mistake="Ordering to last month's sales in a month demand is about to move "
                "- a product you are about to push, discount or pack needs the extra "
                "stock bought a month ahead.",
        related=["7.5", "7.2", "11.2", "7.6"]),
    "7.5": dict(
        does="The weeks of demand you hold on top of forecast.",
        tradeoff="More cover means fewer stock-outs and more cash locked in stock.",
        watch="In-stock rate and weeks of cover; cash balance.",
        mistake="Raising cover after a stock-out that was really a lead-time "
                "problem. Check the supplier first.",
        related=["7.1", "7.2", "11.2", "7.6"]),
    "7.4": dict(
        does="Inspection and testing before stock ships. Cuts defects, returns and "
             "the reviews that follow them.",
        tradeoff="A steady cost against fewer returns and a better rating.",
        watch="Return rate and rating.",
        mistake="Treating returns as a courier problem when the product is the "
                "cause.",
        related=["1.5", "10.4"]),
    "8.2": dict(
        does="Share of orders handled by an outsourced warehouse (3PL) rather than "
             "your own.",
        tradeoff="Capacity with no capex, at a higher cost per order.",
        watch="Fulfilment cost per order and fill rate.",
        mistake="Keeping everything in-house through a peak month and running out "
                "of capacity.",
        related=["8.3"]),
    "8.3": dict(
        does="How deliveries are split between couriers. Cost per order and delivery "
             "success change your results. Days, rural reach and how soon a courier "
             "pays you cash on delivery are for information: in the simulation they "
             "change nothing. Shares must add up to 100%.",
        tradeoff="A reliable courier costs more per order. A cheap one fails more "
                 "deliveries, and each failure loses the sale and still costs you "
                 "the delivery.",
        watch="Delivery success, and delivery cost per order.",
        mistake="Choosing on cost per order alone. Count the failed deliveries "
                "before calling a courier cheap.",
        related=["9.1", "8.2"]),
    "8.5": dict(
        does="What the order looks like when it arrives.",
        tradeoff="Better packaging lifts your rating, and a better rating keeps more "
                 "customers. It costs more on every order. It does not change damage "
                 "or returns.",
        watch="Rating, then repeat order share.",
        mistake="Premium unboxing on a price-led range whose buyers do not come "
                "back for the box.",
        related=["6.1", "1.5"]),
    "9.1": dict(
        does="Whether customers can pay cash on delivery - how most Pakistani "
             "shoppers expect to pay.",
        tradeoff="Cash on delivery turns more visitors into buyers. It also means "
                 "parcels refused at the door, and cash that reaches you about two "
                 "weeks later.",
        watch="Orders, RTO rate, COD receivable and cash.",
        mistake="Switching it off to fix refusals without counting the orders you "
                "lose.",
        related=["9.2", "8.3"]),
    "9.2": dict(
        does="A discount for paying online instead of COD.",
        tradeoff="Shifts customers to prepaid - fewer refusals, faster cash - "
                 "and you pay for it with margin on every prepaid order.",
        watch="Payment mix, RTO rate, cash.",
        mistake="A discount so large it costs more than the refusals it prevents.",
        related=["9.1", "9.3"]),
    "9.3": dict(
        does="Who processes online payments. Gateways differ in how many payments "
             "succeed. They all charge the same fee.",
        tradeoff="A failed payment is a lost order, so compare the success rates.",
        watch="Conversion rate.",
        mistake="Expecting a lower fee from the gateway that fails most often. There "
                "is none.",
        related=["9.1", "9.2"]),
    "9.4": dict(
        does="Whether you check cash-on-delivery orders with the customer before "
             "they ship: not at all, by WhatsApp, or by phone.",
        tradeoff="Fewer parcels are refused. You pay for each check and lose a few "
                 "good orders. Calls stop more refusals than messages and give your "
                 "service team more work.",
        watch="RTO rate, orders, service backlog and rating.",
        mistake="Starting calls without enough people to make them.",
        related=["9.5", "10.1", "9.1"]),
    "9.5": dict(
        does="Whether customers pay part of a large cash-on-delivery order before "
             "it ships. The advance is refunded if the parcel is refused.",
        tradeoff="Fewer large parcels are refused, and you hold some cash sooner. Some "
                 "good customers will not pay first, above all at a store with a low "
                 "rating.",
        watch="RTO rate, orders, average order value and service backlog.",
        mistake="Asking for an advance before customers trust the store.",
        related=["9.4", "9.1", "9.2"]),
    "10.1": dict(
        does="Agents handling calls, chat and complaints. Enter a whole number.",
        tradeoff="Each agent is a fixed monthly cost; too few and response times "
                 "slide.",
        watch="Service backlog now; churn and rating a month later.",
        mistake="Cutting the team in a busy month and paying for it in next "
                "month's churn.",
        related=["11.4", "6.1"]),
    "10.4": dict(
        does="Who pays when a customer sends something back.",
        tradeoff="Free returns bring the most parcels back and a restocking fee the "
                 "fewest. Each return adds a little to your service team's work. The "
                 "policy does not change how many visitors buy.",
        watch="Return rate and service backlog.",
        mistake="Offering free returns on the products that come back most.",
        related=["7.4", "9.1"]),
    "10.5": dict(
        does="Sets your overheads. Lean cuts payroll and warehouse by 45% and gives "
             "customers basic service. Full service costs 35% more and gives them the "
             "best. Standard sits in between. The service customers meet is one of the "
             "five things that earn your brand's standing.",
        tradeoff="Lean saves the same rupees whatever you charge, and costs a premium "
                 "brand the standing that justifies its price. Full service earns a "
                 "premium store more than it costs; at a low price it does not pay "
                 "for itself.",
        watch="Strategy fit in the report, brand standing, and the payroll and "
              "warehouse lines of your P&L.",
        mistake="Charging a premium on lean overheads. Your price promises more than "
                "customers get, standing falls, and orders follow it. Changing every "
                "month is the other one: each change costs PKR 400,000 and starts a "
                "month later.",
        related=["1.1", "1.5", "8.5", "3.9"]),
    "11.1": dict(
        does="Builds a 'customers also bought' engine. Orders are worth about 7% "
             "more once it is live.",
        tradeoff="Capex paid up front, a build period, a monthly running cost, and "
                 "a chance the build fails.",
        watch="AOV after it goes live; capex and technology cost in the P&L.",
        mistake="Starting it in the last months, when too few are left to earn the "
                "cost back.",
        related=["1.2", "5.1"]),
    "11.2": dict(
        does="Builds sharper demand forecasting. It cuts forecast error by about 40%: "
             "fewer stock-outs and less dead stock for the same cover.",
        tradeoff="Capex, a build period, a running cost and a real chance of "
                 "failure - against inventory that works harder every month after.",
        watch="Forecast error, in-stock rate, weeks of cover.",
        mistake="Buying it and keeping the same heavy safety stock, so the benefit "
                "never reaches your cash.",
        related=["7.5", "7.1"]),
    "11.3": dict(
        does="Withdrawn from the game: dynamic pricing had no effect in the "
             "simulation. It can no longer be bought.",
        tradeoff="None now. Teams that paid for it - build and running costs - "
                 "were refunded in cash.",
        watch="The refund line in your Cash sheet.",
        mistake="Looking for it on the form: price your products yourself under 1.1.",
        related=["1.1", "2.2"]),
    "11.4": dict(
        does="Automated first-line support. Each agent can answer 2.5 times as many "
             "contacts.",
        tradeoff="Fast to build and likely to work, with a monthly running cost. It "
                 "multiplies your team, so with no agents it answers nothing.",
        watch="Service backlog and CS cost.",
        mistake="Cutting the whole human team the month it goes live.",
        related=["10.1"]),
    "11.5": dict(
        does="Machine-generated ad creative. It adds no creative quality of its own.",
        tradeoff="A build cost and a monthly cost. In any month you spend under PKR "
                 "300,000 on creative, your creative quality cannot go above 0.75 out "
                 "of 1.",
        watch="Creative quality and CTR.",
        mistake="Buying it and cutting the creative budget. Creative quality comes from "
                "the budget.",
        related=["3.8"]),
    "12.1": dict(
        does="Studies you commission on the Research page. Each answers one "
             "question, costs money, carries a margin of error, and some arrive a "
             "month late.",
        tradeoff="Research buys information, never advantage. It is only worth its "
                 "price if it changes a decision you are about to take.",
        watch="The Research page, where every finding sits beside the decision it "
              "bears on.",
        mistake="Buying studies you will not act on - paying twice, once for the "
                "study and once for the mistake it could have prevented.",
        related=[]),
    "12.5": dict(
        does="A short note on what you are trying to achieve this month and why. "
             "Your instructor reads it; the model ignores it.",
        tradeoff="Two minutes of writing against a month of decisions nobody can "
                 "explain afterwards.",
        watch="Next month's report, against what you said you expected.",
        mistake="Describing what you did instead of what you expect to happen. A "
                "memo that makes a prediction can be checked.",
        related=[]),
    "12.6": dict(
        does="Approves how much the bank may lend you this month, at 22% a year. "
             "The form shows what your month needs: bills due, the stock you are "
             "ordering, marketing and fixed costs, less your cash and the money "
             "coming in. Leave it blank and you borrow nothing new.",
        tradeoff="Borrowing lets you buy stock and keep marketing while customers' "
                 "cash is still on its way; every rupee costs about 1.8% a month "
                 "and weighs on the cash part of your score.",
        watch="The loan line in your report: approved, drawn, repaid and owed - and "
              "whether anything was cut because the loan did not cover the month.",
        mistake="Approving nothing to look prudent, then losing the month's stock "
                "order: a stock-out costs more than the interest would have.",
        related=["12.7", "7.1"]),
    "12.7": dict(
        does="Repays more of the loan than the automatic repayment, which already "
             "sweeps any cash above a month of fixed costs.",
        tradeoff="Less interest against a thinner cushion: cash used to repay is not "
                 "there if next month's bills arrive before your customers pay.",
        watch="Interest in the P&L falling, and cash at month end.",
        mistake="Repaying in a month you are also ordering heavily - you will "
                "borrow it back next month and pay for the round trip.",
        related=["12.6"]),
}

GUIDES = {"marketing": ("Performance marketing guide", "guide_marketing")}


# --- How each decision moves the score ----------------------------------------------
# One record, read in three places: the handbook card ("How it moves your
# score"), the scoring guide (the decisions under each measure) and the
# instructor's console (the levers behind a team's biggest gaps). Each line is
# (measure, "+" for points it can win or "-" for points it can cost, why).
# Measures are the scorecard's own keys (scoring.SCORECARD), plus the two
# halves of decision quality. Only effects the engine models are listed.

MEASURE_NAMES = {
    "gm": "Gross margin", "cm_pre": "Contribution margin before marketing",
    "ebitda": "EBITDA margin",
    "rev_multiple": "Revenue growth", "share_pp": "Market share gained",
    "order_growth": "Orders against a baseline",
    "earned": "Contribution earned, in rupees",
    "volume": "Orders in months that made a contribution",
    "profit": "Profit after overheads", "share_held": "Market share held",
    "repeat_kind": "Repeat orders, for your kind of buyer",
    "debt": "Loan owed at the end", "paying_months": "Months in profit",
    "ltv_cac": "LTV against CAC", "repeat": "Repeat order share",
    "active": "Active customers", "nps": "NPS",
    "delivery": "Delivery success", "leak": "Refused and returned parcel costs",
    "turns": "Stock turns", "service": "Service level",
    "runway": "Runway", "free_cash": "Cash generated", "net_margin": "Net profit margin",
    "decisions": "Decisions taken", "memo": "Board memo",
    "strategy_fit": "Strategy fit",
}

SCORE_IMPACT = {
    "1.1": [
        ("gm", "+", "Your prices and sourcing set what each sale earns over its cost."),
        ("share_pp", "+", "A price customers see as fair for what you sell wins share; one "
                          "above what a segment will pay drives it to rivals."),
        ("repeat", "-", "A discount over 25% turns new customers deal-driven, the fastest "
                        "to leave."),
        ("service", "+", "Local sourcing lands stock in 9 days, imported in 22, so it runs "
                         "out less while an order is on its way."),
    ],
    "1.5": [
        ("nps", "+", "Quality is the biggest part of what customers rate you on."),
        ("leak", "+", "Better products come back less."),
        ("gm", "-", "Claiming a higher tier than your products are sourced at costs the "
                    "difference on every unit sold; a lower tier saves it."),
    ],
    "1.2": [
        ("cm_pre", "+", "Bigger baskets spread the cost of picking, shipping and payment "
                        "over more revenue."),
        ("gm", "-", "A pack priced much below three singles sells at a loss."),
    ],
    "1.3": [
        ("rev_multiple", "+", "Adding products that sell widens what you can win."),
        ("turns", "+", "Dropping lines that do not sell frees stock that sits."),
        ("ebitda", "-", "Changing the range carries restocking costs."),
    ],
    "2.2": [
        ("order_growth", "+", "A discount buys volume."),
        ("gm", "-", "Every point of discount comes straight off the margin."),
        ("repeat", "-", "Over 25%, new customers join as deal-driven and most leave within "
                        "a few months."),
        ("ltv_cac", "-", "Deal-driven customers have the shortest lifetime of any."),
    ],
    "2.4": [
        ("cm_pre", "+", "A bar a little above a typical basket makes customers add items, "
                        "spreading the cost of each delivery."),
        ("order_growth", "-", "Set far above a typical basket, it loses the small orders."),
    ],
    "3.1": [
        ("active", "+", "Your main source of new customers."),
        ("ltv_cac", "+", "Customers won on Meta stay about 16 months on average, far longer "
                         "than TikTok's."),
        ("rev_multiple", "+", "More reach, more orders."),
        ("ebitda", "-", "It is marketing spend: it costs before it earns."),
    ],
    "3.2": [
        ("order_growth", "+", "The highest-intent visitors convert best."),
        ("ltv_cac", "-", "Customers won on search leave faster than Meta's, and clicks cost "
                         "the most."),
        ("ebitda", "-", "It is marketing spend."),
    ],
    "3.4": [
        ("active", "+", "Cheap reach wins customers quickly."),
        ("repeat", "-", "TikTok customers are the quickest to leave of any paid channel, "
                        "about a quarter of them each month."),
        ("ltv_cac", "-", "A short lifetime makes a cheap customer expensive."),
        ("ebitda", "-", "It is marketing spend."),
    ],
    "3.8": [
        ("ltv_cac", "+", "Better creative raises the return on every ad rupee, so customers "
                         "cost less to win."),
        ("leak", "-", "Creative that promises more than the product brings more returns "
                      "the month after."),
        ("ebitda", "-", "It is marketing spend."),
    ],
    "3.9": [
        ("rev_multiple", "+", "Brand builds slowly and fades when you stop: keep it going "
                              "to the last month."),
        ("ltv_cac", "+", "It brings customers you do not pay for click by click."),
        ("nps", "-", "Brand that promises more than the product pulls your rating down."),
        ("ebitda", "-", "It is marketing spend, slow to pay back."),
    ],
    "3.10": [
        ("ltv_cac", "+", "Promoting products that convert and earn makes each ad rupee go "
                         "further."),
    ],
    "3.6": [
        ("order_growth", "+", "Partners bring visitors you would not otherwise reach - more "
                              "the higher the rate, with diminishing returns."),
        ("repeat", "-", "Partner-won customers leave faster than most: about one in five "
                        "a month."),
        ("ebitda", "-", "Commission is paid on every sale they track, including some that "
                        "would have come to you anyway."),
    ],
    "4.1": [
        ("share_pp", "+", "Reaches shoppers who would never find your site."),
        ("active", "+", "More customers, sooner."),
        ("cm_pre", "-", "The marketplace takes a commission on every sale."),
        ("repeat", "-", "Marketplace buyers belong to the marketplace: your CRM cannot reach "
                        "them."),
    ],
    "5.1": [
        ("order_growth", "+", "A better site converts more of the visitors you already pay "
                              "for."),
        ("ltv_cac", "+", "More orders from the same marketing makes each customer cheaper."),
        ("ebitda", "-", "It is a running cost."),
    ],
    "6.1": [
        ("repeat", "+", "Cuts churn by up to 62% and lifts repeat orders by up to 45%, at "
                        "full effect from about PKR 400,000 a month."),
        ("active", "+", "Customers you keep stay counted."),
        ("ltv_cac", "+", "Longer lifetimes raise what each customer is worth."),
        ("ebitda", "-", "It counts as marketing; it does not touch contribution before "
                        "marketing."),
    ],
    "7.2": [
        ("gm", "+", "A cheaper supplier lowers the cost of every unit."),
        ("turns", "+", "A short lead time and small minimum order let you hold less."),
        ("service", "+", "A short lead time runs out less."),
        ("nps", "+", "The supplier's quality is part of what customers rate."),
    ],
    "7.1": [
        ("service", "+", "Enough of what sells, and nothing runs out."),
        ("turns", "-", "Buying far more than you sell leaves stock on the shelf."),
        ("free_cash", "-", "Stock bought is cash spent before it sells."),
        ("ebitda", "-", "Stock held costs money to keep."),
    ],
    "7.6": [
        ("free_cash", "+", "Half the cost of stock that would not sell comes back as cash."),
        ("turns", "+", "Less stock sitting on the shelf."),
        ("ebitda", "-", "The half the supplier keeps is a cost this month."),
    ],
    "7.5": [
        ("service", "+", "More cover, fewer stock-outs."),
        ("turns", "-", "More cover, slower turns."),
        ("free_cash", "-", "Cover is cash sitting on a shelf."),
    ],
    "7.4": [
        ("leak", "+", "Fewer defects, fewer returns."),
        ("nps", "+", "Quality is the biggest part of your rating."),
        ("ebitda", "-", "It is a running cost, at its best from about PKR 250,000 a month."),
    ],
    "8.2": [
        ("leak", "+", "More capacity keeps orders from shipping late, and late parcels are "
                      "refused more."),
        ("cm_pre", "-", "Every order through the 3PL costs more to handle than in your own "
                        "warehouse."),
    ],
    "8.3": [
        ("delivery", "+", "The only lever: delivery success is your couriers' rates, "
                          "weighted by your mix."),
        ("nps", "+", "Reliable delivery lifts your rating."),
        ("cm_pre", "-", "A dearer courier costs more per order - but a failed delivery ships "
                        "both ways and loses the sale."),
    ],
    "8.5": [
        ("nps", "+", "Packaging is part of what customers rate you on."),
        ("cm_pre", "-", "Branded and premium packaging cost more on every order shipped."),
    ],
    "9.1": [
        ("leak", "+", "With cash on delivery off, nothing is refused at the door."),
        ("order_growth", "-", "Most shoppers here expect to pay on delivery; switch it off "
                              "and fewer visitors buy."),
        ("free_cash", "+", "With it off, you are paid sooner."),
    ],
    "9.2": [
        ("leak", "+", "Fewer customers pay on delivery, and fewer of those refuse."),
        ("free_cash", "+", "Prepaid money arrives at once."),
        ("gm", "-", "The discount is paid on every prepaid order."),
    ],
    "9.3": [
        ("order_growth", "+", "A failed payment is a lost order."),
    ],
    "9.4": [
        ("leak", "+", "Fewer parcels are refused at the door."),
        ("cm_pre", "-", "You pay for every check, and a few good orders are lost."),
        ("nps", "-", "Calls without enough people to make them leave other customers waiting."),
    ],
    "9.5": [
        ("leak", "+", "Fewer large parcels are refused at the door."),
        ("order_growth", "-", "Some good customers will not pay before they see the parcel."),
    ],
    "10.1": [
        ("nps", "+", "Tickets answered on time lift rating and NPS. One agent covers about "
                     "1,250 orders a month."),
        ("ebitda", "-", "Each agent is a monthly cost."),
    ],
    "10.4": [
        ("leak", "-", "A generous policy invites more returns."),
        ("nps", "-", "Every return adds work for your service team."),
        ("gm", "-", "Returns that cannot be resold are written off."),
    ],
    "10.5": [
        ("ebitda", "+", "Lean overheads leave more of each month's sales."),
        ("earned", "+", "Service that matches your price keeps the customers who pay it."),
        ("strategy_fit", "+", "Overheads that match your price."),
    ],
    "11.1": [
        ("cm_pre", "+", "Bigger baskets once it is live spread the cost of each order."),
        ("rev_multiple", "+", "More revenue from the same customers."),
        ("free_cash", "-", "Built with cash up front, and it may not work."),
    ],
    "11.2": [
        ("service", "+", "Sharper forecasts, fewer stock-outs."),
        ("turns", "+", "Less dead stock for the same cover."),
        ("free_cash", "-", "Built with cash up front, and it may not work."),
    ],
    "11.3": [],          # withdrawn: no effect on any measure
    "11.4": [
        ("nps", "+", "Multiplies what your team can answer by 2.5."),
        ("ebitda", "+", "Fewer agents for the same service."),
        ("free_cash", "-", "Built with cash up front, and it may not work."),
    ],
    "11.5": [
        ("ltv_cac", "-", "It caps your creative quality when you spend under PKR 300,000 on "
                         "creative, so ads can work less hard."),
        ("free_cash", "-", "Built with cash up front, and it may not work."),
    ],
    "12.1": [
        ("memo", "+", "Evidence for the reasoning in your board memo."),
        ("ebitda", "-", "Each study is a cost."),
    ],
    "12.5": [
        ("memo", "+", "A memo that says what you decided and why, and matches the "
                      "decisions you submitted."),
    ],
    "12.6": [
        ("service", "+", "Approving what the month needs keeps your stock order whole."),
        ("net_margin", "-", "Every rupee borrowed costs 22% a year in interest."),
        ("runway", "+", "Cash to keep trading through a tight month."),
    ],
    "12.7": [
        ("net_margin", "+", "Paying the loan down cuts the interest."),
        ("runway", "-", "Cash used to repay is cash you no longer hold."),
    ],
}


# Measures the new-game card (scoring.PROFIT_CARD) replaced, and by what: the
# decisions that moved the old one move the new one.
NOW = {"ebitda": "profit", "share_pp": "share_held", "order_growth": "volume",
       "repeat": "repeat_kind", "runway": "debt", "free_cash": "debt"}


# Added to an entry's trade-off, and to the help on the decisions form, only in
# games with the rule: BUDGET_ with a shopper budget, PRICE_ with price memory
# (service.rule_notes).
STANDING = {
    "3.9": "It is also one of the five things that earn your brand's standing, which "
           "decides how high a price shoppers accept from you.",
    "7.2": "A weaker product also lowers your brand's standing.",
}
BUDGET_TRADEOFF = {
    "1.1": "Shoppers bring a budget to each category, so the products you sell in it "
           "set how many items each order holds.",
    "1.3": "Shoppers bring a budget to each category: drop its cheaper products and "
           "each order holds fewer items, drop its dearer ones and it holds more. At "
           "market prices the order is worth about the same, so a wider range gains "
           "by drawing more shoppers, not bigger orders.",
}
BUDGET_HELP = {
    "1.3": "Shoppers bring a budget to each category: sell only its dearer products "
           "and each order holds fewer items, only its cheaper ones and it holds more.",
}
PRICE_TRADEOFF = {
    "1.1": "Shoppers know roughly what a store like yours should charge. That fair price "
           "depends on your product quality, your brand standing and what similar stores "
           "charge. Go above it and few leave at first, more leave each month you stay "
           "there, and they remember for a year. A very large rise is noticed at once. Each "
           "category is judged on its own. Your report shows your fair price.",
    "1.5": "Higher quality raises the price shoppers think fair for you, but only as far as "
           "your brand standing has earned it.",
}
PRICE_HELP = {
    "1.1": "Shoppers know roughly what a store like yours should charge. Stay above that "
           "fair price and you lose more of them each month; they remember for a year.",
    "1.5": "Higher quality raises the price shoppers think fair for you, once your brand "
           "standing has earned it.",
}


def impact(code: str, profit: bool) -> list[tuple]:
    """How a decision moves the score, in the words of the card in force."""
    out, seen = [], set()
    for m, sign, why in SCORE_IMPACT.get(code, []):
        key = NOW.get(m, m) if profit else m
        if not profit and key in ("earned", "strategy_fit"):
            continue
        if (key, why) not in seen:
            seen.add((key, why))
            out.append((MEASURE_NAMES[key], sign, why, key))
    return out


def levers_for(measure: str, sign: str | None = None) -> list[str]:
    """The decisions that move a measure, in reading order; "+" only those
    that can win it points."""
    measure = {"earned": "cm_pre", "volume": "order_growth", "profit": "ebitda",
               "paying_months": "ebitda", "share_held": "share_pp", "repeat_kind": "repeat",
               "debt": "free_cash"}.get(measure, measure)
    return [code for code, lines in SCORE_IMPACT.items()
            if any(m == measure and (sign is None or s == sign) for m, s, _ in lines)]
