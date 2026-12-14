<div class="cover">
<div class="cover-kicker">Document VIII</div>
<div class="cover-title">Demonstration Material</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Week 14, presented 10 December 2026</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

Ten minutes of material, five minutes of questions. The brief requires that
actual functional features be demonstrated, so every item below is a live
action against a running system, not a slide describing one.

## Contents

- Before you start
- The arc
- 1 · What it is (45 seconds)
- 2 · The customer lookup (2 minutes)
- 3 · Runway (2 minutes)
- 4 · The fill queue (2 minutes)
- 5 · Ordering (90 seconds)
- 6 · Alerts and Ask (60 seconds)
- 7 · What it will not do (30 seconds)
- Error handling, if the room asks for it
- Questions you should expect

---

## Before you start

Have this running and signed in, on one screen:

```bash
make up                 # the whole stack on http://localhost:8080
```

Two browser tabs:

1. `http://localhost:8080/`, the customer lookup, logged out
2. `http://localhost:8080/staff`, the console, signed in as
   `pharmacist@rxonhand.local`

Allow location when the customer page asks, or the distance sort has nothing
to work with. Do this before the room is watching.

---

## The arc

The order is deliberate: it follows one prescription from a customer asking
whether a drug is in stock, through the counter filling it, to the system
noticing the shelf is running low and ordering more. A reviewer should be
able to see the loop close.

| # | Minutes | Screen | The point being made |
| --- | --------- | ------------- | ----------------------------------------------- |
| 1 | 0:00–0:45 | — | What the system is and who uses it |
| 2 | 0:45–3:00 | Customer lookup | Availability, price, distance, and the honesty switch |
| 3 | 3:00–5:00 | Runway | Days of supply against lead time |
| 4 | 5:00–7:00 | Fill queue | FEFO picking, allergy checking, pharmacist verification |
| 5 | 7:00–8:30 | Ordering | Forecast to purchase order to stock on the shelf |
| 6 | 8:30–9:30 | Alerts, Ask | Expiry, recalls, and the query-whitelist assistant |
| 7 | 9:30–10:00 | — | What it deliberately will not do |

---

## 1 · What it is (45 seconds)

Say, roughly:

> RxOnHand is a pharmacy inventory and customer information system. Two kinds
> of user: a pharmacist at a counter who needs to know what is on the shelf,
> what expires soon, and what to reorder, and a customer who wants to know
> whether a medication is in stock nearby and what it costs before driving
> over.
>
> The chain is twenty-four branches across New Jersey, New York and
> Connecticut. The branch locations are real, they come from the federal
> NPPES registry. The drug catalogue is real, from the openFDA National Drug
> Code directory. The prices are real, from the CMS National Average Drug
> Acquisition Cost file. The inventory is simulated, and the system says so.

Do not spend longer than this. The system argues better than the summary.

---

## 2 · The customer lookup (2 minutes)

**Search `amoxicillin`.** Pick the 875 mg tablet.

Point at, in order:

- the nearest branch that actually has it, with distance in miles
- the cash price per unit
- the availability pill, in stock, limited, not in stock

> Availability is deliberately a band rather than a number. A customer needs
> to know whether it is worth driving over, not how deep the shelf is. Exact
> counts are competitive information and they invite stockpiling during a
> shortage.

**Now search `oxycodone`.** It comes back "call the pharmacy".

> Stock levels for controlled substances are never published by location.
> Publishing which branch is holding CII stock is a robbery and diversion
> risk. The endpoint returns a referral instead, and says why.

**Now flip the toggle to Real data.** This is the moment of the demo.

> Same page, different facts. The pharmacy names are now the real operators
> from the federal registry, 135 Jericho Pharmacy Corp, 106 Drugs Inc, at
> their real addresses with their real phone numbers. The price is the CMS
> national average acquisition cost, labelled as what it is: what pharmacies
> pay, not what they charge.
>
> And availability is gone. It says "not published", because no pharmacy in
> the United States publishes live stock. GoodRx has real prices for tens of
> thousands of pharmacies and shows no stock at all, because they cannot get
> it either.
>
> The switch exists because the moment a real pharmacy's name is on the card,
> an invented stock figure stops being demo data and becomes a false claim
> about a real business that somebody could act on.

If asked why bother building both: the gap between the two modes is the
honest answer to "why not just use real pharmacies", everything the demo
mode does that the real mode cannot is a feature that needs data no public
source provides.

---

## 3 · Runway (2 minutes)

Go to the staff console. It opens on Runway.

- Three figures across the top: how many items run out before a wholesaler
  order could land, how many are inside two lead times, and how long the
  first item has.
- Each bar is days of supply. The vertical line on each bar is that drug's
  lead time.

> The question a pharmacist actually asks is not "how much is left", it is
> "will it last until the order arrives". So the chart puts the two against
> each other. A bar that ends before its line is an item that runs out before
> the delivery.

Click a drug name to open its detail: the forecast, the reorder point, and
the backtest.

> The forecast is Holt's linear method with damping and a day-of-week
> seasonal shape. It is checked by rolling-origin backtest against a
> seasonal-naive baseline, and when it loses to the baseline the result says
> so rather than quietly presenting the number.

---

## 4 · The fill queue (2 minutes)

Four lanes, in the order work moves through them.

**Pull stock** on a waiting fill.

> Stock comes off a specific lot, chosen first-expiry-first-out. The
> quantity is not decremented in place: every movement writes a row to an
> append-only ledger, and the quantity on the batch is a cached projection of
> that ledger. A test holds the two together, so a drift between them fails
> the build rather than silently becoming the new truth.

Point at the **allergy badge** on a card.

> Four states, not two: clear, conflict, not verified, and no allergies on
> file. The two quiet ones are the point. "Not verified" means the system
> could not interpret what is written in the record; "none on file" means
> nobody has asked the patient. Collapsing either into "clear" would turn a
> gap in the data into a clean bill of health.

Find a card in **Needs a pharmacist** and press **Run checks**.

> Allergy matching against the pharmacologic class openFDA publishes,
> adherence by proportion of days covered, and duplicate therapy within a
> class. Drug-drug interaction severity is deliberately absent, and every
> result says so, an interaction checker built on an unvetted source is
> worse than none, because a pharmacist told the system checks interactions
> may stop checking them.

Verify it, and show it move to Ready for pickup.

---

## 5 · Ordering (90 seconds)

- A suggestion carries the forecast confidence that produced it, so a
  low-confidence recommendation is visibly low-confidence at the moment of
  committing money.
- Create the draft, submit it, receive it with lot and expiry.
- Point out that fills held for lack of stock are released automatically
  when their stock lands.

---

## 6 · Alerts and Ask (60 seconds)

Press **Run checks now** on Runway, then open Alerts.

> One call runs expiry projection, dispensing anomalies, transfer
> suggestions and recall matching, and writes alerts. If the openFDA recall
> feed is unreachable the result says recalls were not checked, rather than
> reporting zero recalls; an outage must not read as a clean bill of health.

Open **Ask**.

> The assistant plans over a whitelist of server-side queries. The model
> never sees the database: it names a query and supplies parameters, and the
> server owns the query text, validates the parameters and checks the
> caller's role. Patient queries need a pharmacist, are audited, and their
> rows are never sent to the model; the pharmacist gets the table and
> nobody gets prose about it.

With no API key configured, the plain-language box is off and the queries
still work. Say that: the query layer is the product, the model is a
convenience on top of it.

---

## 7 · What it will not do (30 seconds)

Close here. It is the strongest thing in the presentation.

> Three things this system refuses to do. It will not report a check it
> could not perform as a check that passed. It will not publish controlled
> substance stock by location. And it will not show an invented number under
> a real pharmacy's name.
>
> It is also not HIPAA-compliant and the data is synthetic, which is why the
> banner is on every staff screen.

---

## Error handling, if the room asks for it

The brief invites the audience to choose inputs. These are safe to take:

| Ask them to try | What happens |
| -------------------------------- | ---------------------------------------- |
| A medication that does not exist | "No medication matches that name. Try the generic name." |
| A controlled substance | Availability replaced by a referral to call the pharmacy |
| Pull more units than are on the shelf | Partial fill: stock moves, the balance is recorded as owed, the card keeps a stripe |
| Cancel a fill after stock was pulled | Stock returns to its lot; the dispense record is marked void, not deleted |
| Search in Real data for a drug CMS does not price | "CMS publishes no acquisition cost for this product", not a zero |
| Sign in as the technician | Patient queries disappear from Ask, and are refused even if named directly |

---

## Questions you should expect

**Why is the inventory simulated?**
No pharmacy publishes live stock, and there is no feed to buy. Getting it
requires a data agreement with each pharmacy or its dispensing-software
vendor. The system is built so that the real data it does have is never mixed
with the simulated data under a real name.

**How do you know the forecast is any good?**
It is backtested rolling-origin against a seasonal-naive baseline, and the
result is reported with the forecast. On the current seed it does not beat
the baseline on every series, and it says so.

**What would it take to run this for a real pharmacy?**
A dispensing-system integration for the inventory feed, a licensed clinical
source before interaction checking could be switched on, and a HIPAA
compliance programme, BAAs, audit retention, encryption at rest, access
reviews. The audit log and the role scoping are in place; the rest is not.

**Why solo?**
Answer this plainly and briefly. The work is on the screen.

**What would you do differently?**
The documentation should have been written alongside the code rather than
after it. The system is well ahead of the paperwork, and that is a process
failure, not an accident.
