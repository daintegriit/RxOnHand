# Specification and Design

## RxOnHand

### An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System

---

**Course:** CMPT/CSIT 515 — Software Engineering & Reliability, Fall 2026
**Instructor:** Dr. H. A. Johnson
**Institution:** Montclair State University
**Author, editor and sole contributor:** Darryl Carpenter
**Date:** December 10, 2026
**Source code:** https://github.com/daintegriit/RxOnHand

---

## Contents

**Part I — Requirements and Specification**

1. [Summary](#1-summary)
2. [Requirements specification](#2-requirements-specification)
   - 2.1 [Product scope](#21-product-scope)
   - 2.2 [Product features](#22-product-features)
   - 2.3 [User characteristics](#23-user-characteristics)
   - 2.4 [Constraints](#24-constraints)
   - 2.5 [Assumptions and dependencies](#25-assumptions-and-dependencies)
3. [System user interactions](#3-system-user-interactions)
   - 3.1 [Conventions used in this section](#31-conventions-used-in-this-section)
   - 3.2 [Customer lookup](#32-customer-lookup)
   - 3.3 [Staff authentication](#33-staff-authentication)
   - 3.4 [Runway](#34-runway)
   - 3.5 [Fill queue](#35-fill-queue)
   - 3.6 [Inventory](#36-inventory)
   - 3.7 [Ordering](#37-ordering)
   - 3.8 [Alerts](#38-alerts)
   - 3.9 [Customers](#39-customers)
   - 3.10 [Ask](#310-ask)
   - 3.11 [Sample transcripts](#311-sample-transcripts)
   - 3.12 [Error handling summary](#312-error-handling-summary)
4. [Feasibility](#4-feasibility)
5. [Performance, reliability and security goals](#5-performance-reliability-and-security-goals)
6. [Specification summary](#6-specification-summary)

**Part II — Design** *(continues below Part I)*

7. [Architecture](#7-architecture)
8. [Data model](#8-data-model)
9. [Module specifications](#9-module-specifications)
10. [Interface contracts](#10-interface-contracts)
11. [Error handling philosophy](#11-error-handling-philosophy)
12. [Use case realization](#12-use-case-realization)
13. [Modification and management](#13-modification-and-management)
14. [Appendices](#14-appendices)

---
---

# Part I — Requirements and Specification

## 1. Summary

### What the system is

RxOnHand is a real-time pharmaceutical inventory and customer information system for
a small pharmacy chain. It tracks what is on the shelf at every branch, down to the
individual manufacturing lot; it predicts what will run out and when; it manages the
movement of a prescription from acceptance to collection; and it answers questions
about all of it — both for the staff behind the counter and for the member of the
public standing in front of it.

The name describes the central question the system exists to answer: *is this
prescription on hand, and if not, where is it?*

### Who uses it

Two distinct audiences, served by two separate surfaces with different trust
assumptions.

**Pharmacy staff** use the authenticated staff console. Three roles exist. A
**technician** accepts prescriptions, pulls stock and bags fills. A **pharmacist**
does all of that and additionally performs the verification step that releases a fill
for collection. An **administrator** has the pharmacist's abilities plus access to
reference data and cross-branch views.

**Members of the public** use the customer lookup, which requires no account and
holds no session. They search for a medication and learn whether a nearby branch has
it, what it costs, and how far away that branch is.

### What needs it satisfies

For the pharmacy, three needs that compound each other:

**Knowing what is actually there.** A pharmacy's inventory figure is wrong the
moment it is maintained as a number someone edits. RxOnHand derives it from an
append-only ledger of physical events — receipts, dispenses, returns, adjustments,
write-offs — so the figure on screen is a consequence of recorded movements rather
than an independent assertion that may or may not match the shelf.

**Knowing what is about to stop being there.** Two different ways stock disappears:
it sells, or it expires. The system projects both, per lot, and raises the two as
distinct alerts because the responses differ — one calls for an order, the other for
a transfer or a write-off.

**Knowing what to do about it.** A forecast that does not end in an action is
decoration. The system takes demand projection through a reorder point to a concrete
suggested order, with the supplier's lead time and the forecast's own measured
confidence attached.

For the public, one need: **not making a wasted journey.** Someone who has just been
prescribed a medication wants to know whether it is worth driving to the pharmacy on
the corner, or whether the one four miles away is the better trip.

### The most important features

- Lot-level inventory with first-expiry-first-out picking and an append-only ledger
- A fill workflow enforcing separation of duties between the person who pulls stock
  and the person who verifies it
- Demand forecasting with damped trend and weekly seasonality, validated against a
  seasonal-naive baseline on held-out history
- Expiry projection ranked by value at risk
- Automated recall matching against the openFDA enforcement feed, with automatic
  quarantine of matched lots
- Allergy, adherence and duplicate-therapy checks at the point of verification
- Inter-branch transfer suggestions
- A public, unauthenticated availability and price lookup with distance ranking
- A natural-language assistant operating over a fixed whitelist of validated,
  read-only queries
- A switch between a demonstration data set and real federal registry data

### Physical environment and interfacing systems

The system is designed to run on a single modest Linux host — one virtual machine
with 2 GB of memory is sufficient for a twelve-branch chain — or on a developer's
laptop. The deployed configuration runs four containers behind a reverse proxy:
PostgreSQL, Redis, the API process, and a static web server.

Staff use it in a browser at a workstation behind the counter. The public use it on a
phone, which is why the customer lookup is designed phone-first and asks the browser
for the user's location.

It interfaces with four external systems, all of them public federal data sources and
all of them read-only:

| System | Provides |
|---|---|
| NPPES (CMS) | The national registry of healthcare providers, including pharmacies |
| openFDA NDC Directory | Drug product records: names, strengths, forms, pharmacologic classes |
| openFDA Enforcement | Recall notices, matched against held lots |
| CMS NADAC | National Average Drug Acquisition Cost — weekly, per product |
| US Census Geocoder | Address-to-coordinate resolution for registry pharmacies |

Optionally, the assistant connects to the Anthropic API for its natural-language
planning step. **The system runs without it**, degrading to direct invocation of the
same whitelisted queries rather than to a broken screen.

It does **not** interface with dispensing systems, e-prescribing networks, insurance
adjudication or wholesaler ordering APIs. Section 4.3 explains why, and the Final
Project Evaluation estimates what adding them would cost.

### Performance, security and reliability goals

Summarised here, detailed in section 5.

**Performance.** Every screen is expected to render in under a second against a
twelve-branch, seventeen-drug data set with 330 days of dispensing history. The
forecasting path is the only genuinely expensive computation; it is bounded by
construction, operating on a single drug's daily series rather than a cross-product.

**Security.** JWT access tokens with a short lifetime and separately-typed refresh
tokens; role checks enforced in the service layer rather than in the interface; rate
limiting on the public API keyed by caller identity; and a public surface that cannot
reach the customer table through any code path.

**Reliability.** The governing principle, stated once here and visible throughout the
rest of this document: **a check that could not be performed is never reported as a
check that passed.** An unreachable recall feed reports that recalls were not
checked. An uninterpretable allergy term reports *unknown*, not *clear*. Missing
days-supply data produces no adherence figure rather than a figure of zero. This is
not defensive decoration; it is the difference between a system a pharmacist can rely
on and one that quietly converts ignorance into reassurance.

---

## 2. Requirements specification

### 2.1 Product scope

**The problem.** An independent pharmacy or small chain has three recurring, costly
problems with inventory, and the three are connected.

*Stockouts* send a customer away empty-handed and often permanently — someone who
cannot collect a prescription today frequently transfers it elsewhere. *Expiry waste*
destroys stock that was paid for, and is nearly invisible day to day because an
expiring lot looks exactly like any other stock until the date passes. *Stranded
stock* has one branch short of an item while another branch holds a surplus it will
never sell before it expires.

All three are forecasting failures in different directions. All three are
exacerbated by inventory that is tracked as a single total per drug, because a
total cannot express that half of it expires next month.

**The domain background.** Three facts about pharmacy inventory shape every design
decision in this system, and a reader without pharmacy background needs them:

1. **Stock arrives in lots.** A manufacturing batch has a lot number and an expiry
   date. Two hundred units of a drug may be four lots with four different expiry
   dates. Any system tracking only the total is unable to answer questions it will
   be asked, including the one a recall asks.

2. **A prescription is not a sale.** It is accepted, filled, checked by a pharmacist,
   and then collected — or not collected, sometimes for weeks, sometimes never. The
   moment stock leaves the shelf and the moment money changes hands are different
   moments, and so are the moment the prescription is accepted and the moment it is
   filled.

3. **Verification is a legally distinct act.** A technician may prepare a
   prescription; a pharmacist must check it. Systems that model "staff" as a single
   undifferentiated role cannot express the control that pharmacy practice is built
   around.

**Measurable objectives.** The system is intended to:

- Reduce expiry waste by identifying at-risk lots at least one full lead time before
  expiry, ranked by dollar value at risk
- Reduce stockouts by raising a reorder alert whenever projected days of supply fall
  below the supplier's lead time
- Reduce stranded stock by identifying, for every shortage, whether another branch
  within courier range holds a surplus
- Reduce wasted customer journeys by publishing availability and distance before the
  journey is made
- Produce zero instances of a failed or unperformed check being reported as a passed
  check

### 2.2 Product features

**Inventory**

- Lot-level stock records with lot number, expiry date and quantity on hand
- An append-only transaction ledger (receipt, dispense, adjustment, return,
  expired write-off); the per-lot quantity is a cached projection of this ledger
- First-expiry-first-out picking across lots
- Automatic exclusion of quarantined lots from picking
- Per-branch and cross-branch stock views
- Acquisition cost per product where published

**Prescription fulfilment**

- A fill workflow with seven states and enforced legal transitions
- Separation of duties: the user who pulled stock cannot silently verify it
- Partial fills with a tracked owed balance that requeues as its own fill
- Two distinct hold reasons — stock and clinical — released by different events
- Cancellation that returns units to their original lot with the expiry travelling
  back, hands back the charged refill, and voids rather than deletes the dispense
  events

**Intelligence**

- Daily demand series derived from non-voided dispense events
- Holt's linear forecasting with damped trend and day-of-week seasonality
- Rolling-origin backtest against a seasonal-naive baseline, reported as confidence
- Reorder point from projected demand over lead time plus safety stock from observed
  variance
- Expiry projection ranked by value at risk
- Dispensing anomaly detection
- Early-refill detection from prescription history
- Inter-branch transfer suggestions bounded by courier range
- Recall matching against the openFDA enforcement feed, with NDC normalisation and
  lot-code parsing

**Clinical checks** *(at the point of verification)*

- Allergy matching against established pharmacologic class
- Adherence as proportion of days covered
- Duplicate therapy detection within a class

**Customer-facing**

- Medication search by brand or generic name
- Availability reported in bands, never exact counts
- Price from published acquisition cost
- Distance ranking from the browser's reported position
- Radius widening on request, 50 miles to 200

**Assistant**

- Natural-language questions answered from live data
- Eight whitelisted, parameter-validated, read-only queries
- Role scoping, with two patient-data queries restricted to pharmacists
- Audit logging of every patient-data access
- Patient rows never returned to the language model
- Direct query invocation as a fallback when no model is configured

**Platform**

- Three roles with server-enforced permissions
- Branch scoping on every authenticated screen
- Audit log of patient-data access
- Schema migrations
- A demonstration/real data mode switch
- Four visual themes and two density settings

### 2.3 User characteristics

**Pharmacy technician.** Typically 20–50 years old; high school education plus
vocational certification, often state-registered. Comfortable with the point-of-sale
and dispensing software they use daily, but not technical beyond that. Works at speed
with customers waiting. **Design consequence:** the fill queue is the default
landing place for this role's work; actions are large, labelled with verbs
(*Pull stock*, *Hand over*), and the consequences of each are stated on screen.
Nothing destructive happens without a typed reason.

**Pharmacist.** 25–65; doctoral-level professional education (PharmD) with state
licensure. Clinically expert and technically ordinary. Personally and legally
accountable for every prescription released. **Design consequence:** the
verification screen states plainly what has been checked, what has not, and what
could not be determined. Absence of information is displayed, never inferred.
Interaction checking is declared absent in text, on the screen, at the moment of
verification.

**Pharmacy manager / administrator.** 30–60; business or pharmacy background. Thinks
in money, waste and stockouts rather than in lots. **Design consequence:** the
Runway screen opens with three figures — what runs out before an order can land, what
is inside two lead times, and how long until the soonest item is gone. Expiry risk is
ranked by dollar value.

**Member of the public.** Any adult; no assumed technical skill; frequently unwell,
anxious, or acting for someone else; usually on a phone, often one-handed, sometimes
in a car park. May not know whether the drug they want is the brand or the generic.
**Design consequence:** one question on the page, search accepting either name,
results ordered by distance, no account, no jargon, and no exposure of anything that
would make the page a reconnaissance tool.

### 2.4 Constraints

**Regulatory.** The system handles information that would be protected health
information in production use. It has not undergone HIPAA compliance work. The
consequence is architectural and permanent in this version: all patient data is
synthetic, a banner declaring this appears on every staff screen, and the public API
cannot reach the customer table by any route.

**Clinical liability.** Drug-drug interaction severity requires a licensed clinical
database. The system does not include one and therefore does not check interactions,
and says so on the verification screen. An approximate interaction checker is more
dangerous than none, because it teaches a pharmacist to stop looking.

**Controlled substances.** The public API refuses to publish availability of
controlled substances by location. This is a deliberate reduction in function.

**Data licensing.** Every external data source used is federal public-domain data.
No commercially licensed drug database, interaction file or pricing feed is used,
which bounds what the clinical checks can do.

**Platform.** Python 3.12+ with FastAPI and SQLModel on the server; React 18 with
TypeScript and Vite on the client; PostgreSQL in deployment and SQLite in tests;
Redis for rate limiting. Schema changes go through Alembic migrations — after the
first migration landed, deleting the database stopped being an upgrade path.

**Resource.** One developer, one semester, alongside a full course load. This is the
binding constraint on scope and is addressed in section 4.

### 2.5 Assumptions and dependencies

**Assumed about the environment**

- Branches have continuous network access to the server
- Staff workstations run a current browser
- Customers' phones can supply geolocation when permission is granted; the lookup
  degrades to unranked results when it is not
- One pharmacy chain per deployment; the system is not multi-tenant

**Assumed about the data**

- Received stock has a readable lot number and expiry date. This is enforced rather
  than assumed: receiving requires both, because units lacking them cannot
  participate in FEFO picking, expiry projection or a recall
- Dispense history is sufficient for forecasting — the seeder generates 330 days, and
  the forecaster reports low confidence rather than refusing when history is thin
- NDC codes in the openFDA directory are stable at the labeler-plus-product level,
  which is the key the system normalises to

**External dependencies**

| Dependency | Failure behaviour |
|---|---|
| openFDA NDC directory | Import fails loudly; existing catalogue unaffected |
| openFDA enforcement feed | Recall check reports *not checked* with the reason; **never** reports zero recalls |
| CMS NADAC | Import fails with the years it searched named; existing prices unaffected |
| NPPES | Import fails loudly; existing store records unaffected |
| Census geocoder | Un-geocoded stores are excluded from distance ranking rather than placed at a default coordinate |
| Anthropic API | Assistant returns 503 with an explanatory message; direct queries continue to work |
| Redis | Rate limiting unavailable; this is treated as a deployment fault, not a soft degradation |

**Assumed about users**

- Staff are trained in pharmacy practice; the system enforces process, it does not
  teach practice
- A pharmacist verifying their own pull is a real situation on a lone shift, so it is
  permitted and **recorded**, not forbidden
- Members of the public will not read instructions

---

## 3. System user interactions

### 3.1 Conventions used in this section

In the transcripts, `UPPER CASE` marks what the user types or chooses, and ordinary
case marks what the system displays. Message wording is indicative; the stated
behaviour is binding.

Each interaction below is described as: the input accepted, its legal values, what
the system does with a valid input, what it does with an invalid or unexpected one,
and what the user sees in each case.

### 3.2 Customer lookup

**Address:** `/` · **Authentication:** none

#### Input: medication search

- **Accepted:** 2 to 100 characters. Letters, digits, spaces, hyphens. Brand or
  generic name, whole or partial, case-insensitive.
- **Fewer than 2 characters:** the search button is disabled; no request is made.
- **No match:** "No medication matches that name." The input is retained so it can
  be corrected rather than retyped.
- **Match:** up to 20 products, each with name, strength and form, as selectable
  options.

#### Input: location permission

- **Granted:** latitude and longitude from the browser; results ranked by distance.
- **Denied or unavailable:** the search proceeds. Availability is reported; distance
  is not. The page states that distances are unavailable without location rather
  than silently omitting the column.
- **Never:** the system does not ask for, store or accept a typed address. The
  browser's coordinate is used for the request and not persisted.

#### Input: product selection

Selecting a product issues an availability query at a 50-mile radius.

**Output when a branch has it:**

```
Amoxicillin 500 mg capsule
In stock at RxOnHand Clifton — 3.2 miles away
$0.0421 per capsule (NADAC, effective 2026-12-01)

Also at:
  RxOnHand Montclair       6.8 mi    In stock
  RxOnHand Newark Ironbound 9.1 mi   Low stock
```

**Output when nothing within 50 miles has it:**

```
No branch within 50 miles has it on the shelf right now.
                                        [ Look further afield ]
```

The button re-queries at 200 miles.

**Output for a controlled substance:**

```
Stock for controlled medications isn't published.
Please call the branch.
```

This is returned regardless of actual stock. The refusal is the designed behaviour,
not an error.

#### Deliberate output restrictions

1. **Availability is banded, never counted.** `in_stock`, `low`, `out`. A precise
   public count tells a thief whether a trip is worthwhile.
2. **Controlled substances are never located.** As above, and for a sharper version
   of the same reason.
3. **No patient data, in any form.** The public API does not query the customer table
   on any code path. Not a name, not a count, not an initial.

#### Input: data mode

A switch chooses between **demo** and **real**.

- **Demo:** the invented RxOnHand chain. Full simulated stock, prices and hours.
- **Real:** only pharmacies carrying an NPI and a registry source name. No stock
  figures and no opening hours, because no public registry publishes either. The
  count of hidden demonstration branches is reported rather than silently dropped.

Real mode never displays an invented figure under a real business's name. A
registry record whose street address cannot be cleanly separated from the business
name is dropped from results entirely rather than displayed with the business name
embedded in its address.

### 3.3 Staff authentication

**Address:** `/staff/login`

- **Input:** email address and password.
- **Valid:** an access token and a refresh token are issued, the user's home branch
  is selected, and the user lands on Runway.
- **Invalid:** "Those details weren't recognised." The response does not distinguish
  an unknown email from a wrong password, and takes the same time either way.
- **Expired access token:** refreshed silently using the refresh token. The user
  notices nothing.
- **Expired refresh token:** return to sign-in. Refresh tokens carry a distinct
  `typ` claim and an access token cannot be presented in their place.

### 3.4 Runway

**Address:** `/staff` · **Roles:** all

**Output, on load.** Three derived figures: items that run out before an order could
land; items inside two lead times; days until the soonest item is exhausted and which
item that is. All three are computed from the rows displayed beneath them, so the
summary and the detail cannot disagree.

Below, one bar per stocked item showing days of supply with a marker at the
supplier's lead time. A bar ending before its marker is a stockout in progress.

**Input: Run checks now.** Runs expiry projection, dispensing anomaly detection,
early-refill detection, transfer analysis and reorder suggestion; writes alerts; and
reports:

```
3 lots at risk of expiring ($412.80), 1 dispensing flag, 0 early refills,
2 transfer suggestions, 5 to reorder. See Alerts.
```

Recalls are reported on a separate line, and this is the clearest instance of the
system's governing rule:

```
147 recall notices checked, 1 lot quarantined.
```

or, when the feed could not be read:

```
Recalls were not checked: openFDA enforcement endpoint timed out
```

Never `0 recalls`. A feed that could not be read is an unknown, and rendering an
unknown as a zero converts an outage into a clean bill of health.

**Empty state.** With no dispensing history, "Nothing is moving yet" rather than a
zero.

### 3.5 Fill queue

**Address:** `/staff/queue` · **Roles:** all, with verification restricted

**Output.** Five lanes: *Waiting*, *Being filled*, *Needs a pharmacist*, *Ready for
pickup*, and a separate *On hold* section showing each hold's reason.

#### Input: Pull stock

- **Preconditions:** fill is `queued` or `in_progress`.
- **Effect:** stock is picked FEFO across non-quarantined lots; a `dispense`
  transaction is written per lot touched; the fill moves to
  `awaiting_verification`; the puller's identity is recorded.
- **Insufficient stock:** the fill is **partially filled**. The available quantity
  is dispensed, the shortfall is recorded as owed, and the fill proceeds. A short
  shelf is a real event rather than an error condition.
- **No stock at all:** the fill moves to `on_hold` with a stock reason.

#### Input: Run checks

Computes the clinical checks for the fill and displays them:

```
Allergy        CONFLICT — penicillin (established pharmacologic class)
Adherence      PDC 0.71 over 180 days
Duplicate      None found

Drug interactions are not checked by this system. Verify them separately.
```

Allergy resolves to exactly one of four states:

| State | Meaning |
|---|---|
| `conflict` | A recorded allergy matches this product's class |
| `clear` | Something was checked **and** nothing was left uninterpreted |
| `unknown` | At least one recorded allergy could not be interpreted as a drug class |
| `none_on_file` | No allergies recorded for this customer |

`clear` requires both conditions. An allergy term the system cannot map — a recorded
"sulfa" entered in a form it does not recognise — produces `unknown`. Terms that are
recognised but are not drug classes at all, such as latex or NKDA, are set aside
explicitly and do not block a `clear` result.

Adherence returns **no value** rather than 0.0 when days-supply data is missing.

#### Input: Verify

- **Precondition:** fill is `awaiting_verification`; caller is a pharmacist or admin.
- **Technician:** the buttons are replaced by "Waiting on a pharmacist". The server
  refuses the call independently of what the interface offers.
- **Caller pulled this fill:** the button reads **Verify (self-check)** and the
  action records that one person performed both steps. A lone pharmacist on a Sunday
  shift is real, so this is a recorded exception rather than a silent one or a
  blocked one.
- **Effect:** fill moves to `ready`; verifier identity and timestamp recorded.

#### Input: Send back

Prompts for a reason, which is required. Returns the fill for a question that must be
answered before it can proceed. The reason is stored.

#### Input: Hand over

- **Precondition:** fill is `ready`.
- **Effect:** fill moves to `picked_up`; collection timestamp recorded.

#### Input: Queue the N owed

Appears on a partially-filled fill at pickup. Raises the outstanding balance as its
own queued fill, so the remainder is attached to the customer and waiting on stock
rather than lost at the counter.

#### Input: Cancel

Prompts for a required reason, then:

1. Returns dispensed units **to the lot they came from**, with the expiry date
   travelling back, so a returned unit does not become immortal stock
2. Hands back any charged refill
3. **Voids** the dispense events rather than deleting them

Voided events remain in the audit trail and are excluded from demand history. A
cancelled fill was never demand, and counting it would bias every forecast
downstream.

**Illegal transitions** — pulling an already-verified fill, verifying a cancelled one
— are refused by the service layer with an explanatory message. The state machine is
enforced in one place, not in each screen.

### 3.6 Inventory

**Address:** `/staff/inventory` · **Roles:** all

Columns: Item, NDC, On hand, Lots, First expiry, Price. Search narrows by name.

**First expiry is the operative column.** Two hundred units across four lots with the
nearest expiring in eleven days is a completely different situation from two hundred
units expiring in two years, and the total cannot distinguish them. Expiry dates are
colour-coded by urgency.

Selecting an item shows projected demand with the forecast chart, and every lot with
number, quantity and expiry. **Quarantined lots are marked and are not pickable.**

### 3.7 Ordering

**Address:** `/staff/ordering` · **Roles:** all; submission restricted to pharmacist
and admin

#### Suggestions

Each drug below its reorder point, with suggested quantity, supplier lead time, and
**the backtest confidence of the forecast that produced it**. A model that loses to
the seasonal-naive baseline on held-out history says so on the line, so a weak
recommendation is visibly weak at the moment money is committed.

#### Draft → submitted

Accepting a suggestion creates a `draft` order, which is editable and promises
nothing. **Submit** sends it and moves it to `submitted`.

#### Input: Book in delivery

**Required per line:** quantity received, **lot number**, **expiry date**. All three.

- **Missing lot or expiry:** refused with an explanation. Units without them cannot
  take part in FEFO picking, expiry projection or a recall, which makes them worse
  than useless on the shelf — they occupy space while being untrackable.
- **Expiry in the past:** refused.
- **Quantity exceeding ordered:** refused, naming the quantity still outstanding on
  that line. A line can be received up to what was ordered and no further; a genuine
  over-shipment is handled as a separate order rather than silently absorbed.
- **Effect:** a `receipt` transaction per line; a new or updated batch; order moves
  to `received`, or `partial` if lines remain.

**On receipt, fills held for stock reasons on that drug are released.** Fills held
for clinical reasons are not. A fill held because of a question for the prescriber
has nothing to do with the wholesaler, and reviving it on delivery would put a
clinical hold back on the bench without anyone having decided to.

#### Input: Close short / Cancel

Both require a typed reason. *Close short* finalises an order whose outstanding lines
will not arrive; *Cancel* withdraws an order that has not shipped.

### 3.8 Alerts

**Address:** `/staff/alerts` · **Roles:** all

Six kinds at three severities:

| Kind | Raised when |
|---|---|
| `stockout_risk` | Days of supply shorter than lead time |
| `reorder_due` | Stock below reorder point |
| `expiry_risk` | A lot will expire before it can reasonably sell |
| `transfer_suggestion` | Another branch holds surplus of a local shortage |
| `dispense_anomaly` | Dispensing volume departs sharply from pattern |
| `recall` | A held lot matches an enforcement notice |

**De-duplication.** Each alert carries a dedupe key. Re-running the checks updates an
existing unacknowledged alert rather than stacking copies, so repeated runs do not
make the list unreadable.

**Acknowledge** clears an alert. The same condition can raise it again on a later
run — acknowledging means "seen", not "resolved".

**Recall specifics.** A matched lot is quarantined automatically and becomes
unpickable. A lot code that **cannot be parsed** against the notice raises an alert
for a pharmacist to read it by hand rather than quarantining on a guess. Both
over-quarantine and under-quarantine cause harm, and a parser that cannot read a lot
code is not the right thing to choose between them.

### 3.9 Customers

**Address:** `/staff/customers` · **Roles:** all; patient detail restricted

Search by last name. Results carry allergies as a flag on the row itself, so a record
cannot be opened without them being visible. Opening a customer shows fill history
and active prescriptions.

**Every access is written to the audit log** — who, which record, when — including
access through the assistant.

### 3.10 Ask

**Address:** `/staff/ask` · **Roles:** all; two queries restricted

**Input:** a question in ordinary language. Example: `DO WE HAVE AMOXICILLIN?`

**What happens.** The planner selects from a fixed whitelist of eight read-only
queries and supplies parameters. Parameters are validated and clamped before
execution: **at most 50 rows, at most 365 days, at most 3 planning steps**.

The assistant **cannot compose a query**. This is a security boundary, not a
performance choice: an assistant that generates SQL against a pharmacy database is
one crafted prompt away from being a data-exfiltration tool, whereas an assistant
that can only call `stock_for_drug("amoxicillin")` is not.

| Query | Returns | Restricted |
|---|---|---|
| `stock_for_drug` | On-hand and earliest expiry for a named drug | |
| `expiring_within` | Lots expiring within N days by value at risk | |
| `drugs_below_reorder_point` | Drugs under reorder point with suggested order | |
| `supplier_lead_times` | Lead time and minimum order by supplier | |
| `stock_across_stores` | Branches holding a drug, this one first | |
| `queue_summary` | Open fills here by status | |
| `customer_fill_history` | One customer's fill history | **Pharmacist** |
| `customer_active_prescriptions` | One customer's active prescriptions | **Pharmacist** |

**Patient data handling.** Three rules on the two restricted queries:

1. A technician's request is refused by the server with a message naming the
   requirement.
2. Every execution is written to the audit log as if the record had been opened by
   hand.
3. **The rows are never shown to the language model.** They are returned to the
   screen directly. The model is told a patient query ran and how many rows it
   produced, and the model's own closing prose is discarded in favour of a summary
   generated from the non-patient context.

The model helps the user *reach* patient data; it never *reads* it.

**No model configured.** The question box returns HTTP 503 with a message saying the
planner is unavailable. The whitelisted queries remain listed and directly
invocable by name with parameters. The system degrades to a narrower tool, not to a
broken screen.

**Refusal.** A question that no whitelisted query can answer produces a refusal
naming what the assistant can do, not a guess.

### 3.11 Sample transcripts

#### Transcript A — a customer checks availability

```
                 RxOnHand — What do you need to pick up?

  Search:  AMOXICILLIN

                 Amoxicillin 500 mg capsule
                 Amoxicillin 250 mg/5 mL suspension
                 Amoxicillin and Clavulanate 875 mg tablet

  Select:  AMOXICILLIN 500 MG CAPSULE

                 [Browser] RxOnHand wants to know your location.
  Choose:  ALLOW

                 Amoxicillin 500 mg capsule
                 In stock at RxOnHand Clifton — 3.2 miles away
                 $0.0421 per capsule (NADAC, effective 2026-12-01)

                 Also at:
                   RxOnHand Montclair         6.8 mi   In stock
                   RxOnHand Newark Ironbound  9.1 mi   Low stock

  Search:  OXYCODONE
  Select:  OXYCODONE 5 MG TABLET

                 Stock for controlled medications isn't published.
                 Please call the branch.
```

#### Transcript B — a technician and a pharmacist fill a prescription

```
  Sign in: TECH@RXONHAND.LOCAL / ********

                 Demo system — every patient, prescription and fill below
                 is synthetic. Not for clinical use.

                 Runway — Clifton
                 2  run out before an order lands
                 5  inside two lead times
                 4d until amlodipine runs out

  Choose:  FILL QUEUE

                 Waiting (3)
                   #1182  M. Alvarez   Lisinopril 10 mg x 30
                   ...

  Select:  #1182
  Choose:  PULL STOCK

                 Pulled 30 of 30 from lot B7741X (expires 2027-04-30).
                 Moved to: Needs a pharmacist.

  Select:  #1184
  Choose:  PULL STOCK

                 Only 12 of 30 available.
                 Partially filled: 12 dispensed, 18 owed.
                 Moved to: Needs a pharmacist.

  Choose:  SIGN OUT
  Sign in: PHARMACIST@RXONHAND.LOCAL / ********
  Choose:  FILL QUEUE  →  #1182  →  RUN CHECKS

                 Allergy     CLEAR — 2 allergies on file, none in this class
                 Adherence   PDC 0.94 over 180 days
                 Duplicate   None found

                 Drug interactions are not checked by this system.
                 Verify them separately.

  Choose:  VERIFY

                 Verified by D. Carpenter, PharmD.
                 Moved to: Ready for pickup.

  Choose:  #1183  →  RUN CHECKS

                 Allergy     UNKNOWN — 1 allergy on file could not be
                             interpreted as a drug class: "sulfa drugs?"
                 Adherence   No days-supply recorded; adherence unavailable
                 Duplicate   None found

  Choose:  SEND BACK
  Reason:  CHECK SULFA ALLERGY WITH PATIENT BEFORE DISPENSING

                 Sent back. Reason recorded.
```

Fill #1183 is the transcript's point. Two different kinds of absence — an allergy
that could not be interpreted, and adherence that could not be computed — are both
displayed as absences. Neither is rendered as a pass.

### 3.12 Error handling summary

| Condition | Response |
|---|---|
| Search string under 2 characters | Button disabled; no request |
| No product matches | Stated plainly; input retained |
| Location permission denied | Availability shown; distance stated as unavailable |
| Nothing in radius | Stated, with an option to widen to 200 miles |
| Controlled substance, public query | Refused by policy, regardless of stock |
| Bad credentials | Single message; email and password not distinguished |
| Access token expired | Refreshed silently |
| Refresh token expired | Return to sign-in |
| Technician attempts verification | Server refusal naming the requirement |
| Verifier is the puller | Permitted, labelled self-check, recorded |
| Insufficient stock on pull | Partial fill with owed balance |
| No stock on pull | Hold with stock reason |
| Receiving without lot or expiry | Refused with the reason |
| Expiry date in the past | Refused |
| Over-receipt | Refused, naming the quantity still outstanding |
| Illegal state transition | Refused by the service layer |
| Recall feed unreachable | "Recalls were not checked", with the reason |
| Lot code unparseable | Alert for pharmacist review; no quarantine on a guess |
| Allergy term uninterpretable | State `unknown`; never `clear` |
| Days-supply missing | No adherence figure; never 0.0 |
| Store not geocoded | Excluded from distance ranking |
| Assistant: unanswerable question | Refusal naming available capabilities |
| Assistant: restricted query, wrong role | Refusal naming the requirement |
| Assistant: no model configured | 503 with explanation; direct queries still work |
| Rate limit exceeded | 429 with retry window |

---

## 4. Feasibility

### 4.1 Major classes and relationships

Sixteen persisted entities, in five groups.

**Reference:** `Store`, `Supplier`, `Drug`, `StorePrice`
**Stock:** `Batch`, `InventoryTxn`
**People and prescriptions:** `Customer`, `Prescription`, `Fill`, `DispenseEvent`
**Purchasing:** `PurchaseOrder`, `PurchaseOrderLine`
**System:** `User`, `Alert`, `Recall`, `AuditLog`

The relationships that carry the design:

```
Drug ──< Batch ──< InventoryTxn        a drug has lots; a lot has a movement history
            │
            └──< DispenseEvent          a dispense names the lot it came from

Customer ──< Prescription ──< Fill ──< DispenseEvent
                                 │
                                 └── owed balance ──> new Fill

PurchaseOrder ──< PurchaseOrderLine ──> Batch   (created on receipt)

Store ──< Batch, Fill, PurchaseOrder, Alert, User
```

Two of these edges are load-bearing and would be easy to get wrong:

**`DispenseEvent` names its `Batch`.** Not just its drug. Without this, a
cancellation cannot return units to the lot they came from, and the expiry date of
returned stock is lost — the units become immortal.

**`InventoryTxn` is append-only and `Batch.quantity_on_hand` is a cached projection
of it.** The quantity is never the source of truth; it is a denormalisation for query
speed, reconstructible from the ledger at any time.

### 4.2 The skeletal system

The core that had to work for anything else to mean anything:

1. `Drug`, `Batch`, `InventoryTxn` with the ledger invariant
2. FEFO picking
3. The `Fill` state machine with role separation
4. Authentication and role enforcement
5. One read-only public endpoint

Everything else — forecasting, recalls, transfers, clinical checks, the assistant,
the public price lookup — was built on that base and could have been dropped without
the base becoming meaningless.

### 4.3 What is not included, and why

So that reading between the lines does not promise more than was delivered:

| Not included | Why |
|---|---|
| Drug-drug interaction checking | Requires a licensed clinical database; an approximation would be more dangerous than absence |
| E-prescribing (NCPDP SCRIPT) | Network membership and certification; outside a semester |
| Insurance adjudication | Clearinghouse contracts; outside a semester |
| Wholesaler ordering integration | Supplier APIs are commercial and per-supplier |
| Point of sale / payment | Different system; no overlap with inventory logic |
| Controlled-substance reporting (PDMP) | State-by-state regulatory integration |
| Barcode scanning | Hardware-dependent; the data model supports it, the interface does not |
| Multi-tenancy | One chain per deployment |
| Offline operation | Assumes continuous network |
| Auto-ordering | Deliberate: the forecaster proposes, a person commits |
| Real patient data | No HIPAA compliance work has been done |

### 4.4 Feature packages, in the order they could be added

Independently addable, roughly in order of value per unit of work:

**Package A — barcode scanning at receipt and pull.** The data model already carries
lot and NDC; this is an interface and hardware-integration task. Largest practical
gain for a working pharmacy.

**Package B — confidence gating on suggestions.** The backtest already computes
whether the model beats the seasonal-naive baseline; nothing currently acts on it. A
suggestion from a losing model should be suppressed or demoted. Small, and currently
a known weakness.

**Package C — transfer execution.** Transfers are suggested but not executed. The
ledger supports it: a transfer is a paired dispense and receipt with the lot identity
and expiry preserved across branches.

**Package D — wholesaler ordering integration.** Replaces the manual submit step.
Per-supplier work.

**Package E — scheduled job runner.** The nightly checks exist and run on demand;
they are not scheduled. A scheduler and a run history.

**Package F — clinical interaction checking.** Requires licensing; architecturally a
new check alongside the three existing ones.

### 4.5 Retreat order

Had time run short, components would have been dropped in this order, most expendable
first:

1. The assistant — valuable, demonstrative, not operationally essential
2. Themes and density settings
3. Transfer suggestions — the data supports manual inspection
4. Dispensing anomaly detection
5. Recall matching — a pharmacy can read FDA notices by hand
6. Real federal data imports — the seeder would stand alone
7. Clinical checks
8. Forecasting — reorder points could be static thresholds
9. The public lookup

The skeletal system of section 4.2 is not on this list. If it did not work, there was
no project.

---

## 5. Performance, reliability and security goals

### Performance

| Operation | Target | Basis |
|---|---|---|
| Screen render (staff) | < 1 s | 12 branches, 17 drugs, 330 days history |
| Public availability query | < 500 ms | Bounded by radius and a 50-row cap |
| Nightly check batch | < 30 s | All branches, all drugs |
| Forecast for one drug | < 200 ms | 330-point series |

The forecasting path is the only computation expensive enough to matter, and it is
bounded by construction: it operates on one drug's daily series at a time rather than
on a cross-product of drugs and branches.

**These targets were not measured under load.** They are design intentions met in
local use. The Final Project Evaluation records this as a genuine gap rather than
presenting unmeasured targets as results.

### Memory and storage

The deployed stack is sized for a 2 GB virtual machine: PostgreSQL, Redis, one API
process and a static web server. Storage grows with the transaction ledger, which is
append-only by design — roughly 100 bytes per movement, so a branch dispensing 200
prescriptions a day accumulates on the order of 7 MB a year.

### Reliability

**The governing rule.** A check that could not be performed is never reported as a
check that passed. Its instantiations:

| Module | Unknown is reported as |
|---|---|
| Recall matching | "Recalls were not checked", with the reason |
| Recall lot parsing | Alert for pharmacist review; no quarantine on a guess |
| Allergy checking | `unknown`, never `clear` |
| Adherence | No value, never 0.0 |
| Forecasting | Confidence from backtest, surfaced on every suggestion |
| Geocoding | Store excluded from ranking, never placed at a default coordinate |

**Data integrity.** Stock figures are derived from an append-only ledger. Cancellation
voids rather than deletes. Schema changes go through migrations.

**Degradation.** Loss of the Anthropic API degrades the assistant to direct queries.
Loss of an openFDA feed degrades that check to a declared unknown. Neither takes the
system down.

### Security

| Control | Implementation |
|---|---|
| Authentication | JWT access tokens, short-lived |
| Session continuity | Separate refresh tokens with a distinct `typ` claim; an access token cannot be presented as one |
| Authorisation | Role checks in the service layer, not the interface |
| Branch scoping | Every authenticated query bounded by the selected store |
| Rate limiting | Redis fixed-window, keyed on caller identity derived from `X-Forwarded-For` |
| Audit | Every patient-data access logged, including via the assistant |
| Public surface | Cannot reach the customer table on any code path |
| Assistant | Fixed query whitelist; validated and clamped parameters; patient rows never shown to the model |
| Transport | TLS terminated at the reverse proxy |
| Secrets | Environment only; never committed. The repository contains templates with empty or clearly-marked development values |

**Explicit non-goal.** This system is not HIPAA-compliant and must not be loaded
with real patient records. The constraint is stated in the specification, in the
user manual, in the README, and on every staff screen.

---

## 6. Specification summary

RxOnHand is a pharmaceutical inventory and customer information system for a small
pharmacy chain, with two surfaces: an authenticated staff console and a public
medication lookup.

**The main points to carry forward into the design:**

**Inventory is tracked per lot, and derived from an append-only ledger.** Not as a
total, and not as an editable number. This single decision determines the data model,
makes FEFO picking and recall quarantine possible, and makes a correct cancellation
possible.

**A prescription is a state machine, not a row with a flag.** Seven states, enforced
transitions, separation of duties between puller and verifier, two distinct hold
reasons released by different events, and partial fills as a normal path rather than
an error.

**Unknowns are displayed as unknowns.** Every module reports the difference between
"checked and clear" and "could not be checked". This rule, more than any feature,
is what the system is.

**The public surface is defined by what it refuses.** Banded availability, no
controlled-substance locations, no access to patient data on any path.

**Intelligence proposes; people commit.** The forecaster suggests orders and carries
its own measured confidence to the point of decision. Nothing orders itself.

**Everything the system claims about the real world is traceable to a federal public
source** — NPPES for pharmacies, openFDA for products and recalls, CMS NADAC for
prices — and everything invented is labelled as invented, on every screen that shows
it.

Part II describes how these requirements are realised: the architecture, the data
model, each module's contract, the interfaces between them, and the error-handling
discipline that carries the governing rule into code.

---
---
# Part II — Design

## 7. Architecture

### 7.1 Layers

The system is a four-layer stack. Each layer may call only the layer beneath it, and
the rule is enforced by import discipline rather than by convention: no module in
`services/` imports from `api/`, and no module in `models.py` imports anything from
the project at all.

```
┌─────────────────────────────────────────────────────────────┐
│  BROWSER                                                     │
│  React 18 + TypeScript + Vite                                │
│  Staff console (authenticated)  │  Customer lookup (public)  │
└───────────────────────┬──────────────────────────────────────┘
                        │ HTTPS, same-origin /api
┌───────────────────────▼──────────────────────────────────────┐
│  API LAYER — FastAPI routers (backend/app/api/routes/)       │
│  auth catalog stock fills purchasing customers alerts        │
│  intelligence assistant public stores                        │
│  Responsibilities: HTTP, serialisation, authentication,      │
│  rate limiting. NO business rules.                           │
└───────────────────────┬──────────────────────────────────────┘
┌───────────────────────▼──────────────────────────────────────┐
│  SERVICE LAYER                                               │
│  services/          inventory fills purchasing allergy       │
│                     geo ndc alerts reference_data ratelimit  │
│  ai/                forecasting risk recall transfers        │
│                     clinical queries assistant               │
│  Responsibilities: every business rule, every state          │
│  transition, every role check that matters.                  │
└───────────────────────┬──────────────────────────────────────┘
┌───────────────────────▼──────────────────────────────────────┐
│  DATA LAYER — models.py (SQLModel) + Alembic migrations      │
│  PostgreSQL in deployment, SQLite in tests                   │
└──────────────────────────────────────────────────────────────┘
```

### 7.2 The rule that shapes the architecture

**Business rules live in the service layer, never in the API layer and never in the
interface.**

This is why a technician who reaches the verification endpoint directly is refused
even though the button was never rendered for them: the check is in
`services/fills.py`, not in `Queue.tsx` and not in the router. The interface hiding a
control is a convenience for the user, not a security measure.

The practical test applied throughout: *if the frontend were deleted entirely, would
every rule still hold?* Where the answer was no, the rule was in the wrong layer.

### 7.3 Intelligence modules as plug-ins

The five intelligence modules — forecasting, expiry/anomaly risk, recall, transfers,
clinical — implement a common abstract contract rather than being endpoints of their
own:

```python
class AIModule(ABC):
    key: str
    name: str
    description: str
    status: ModuleStatus          # IMPLEMENTED | PARTIAL | PLANNED
    requires: list[str]           # data prerequisites, surfaced to the API

    @abstractmethod
    def run(self, session: Session, **kwargs) -> ModuleResult: ...
```

Every module returns the same envelope — `{module, generated_at, data, notes,
confidence}` — and registers itself into a module registry. The API exposes them
generically, so adding a sixth module means writing one class, not touching a router.

Two details are deliberate. A module whose prerequisites are unmet raises
`NotImplementedYet`, and **the API turns that into a 501 rather than into an empty
result** — the distinction between "nothing found" and "could not look" is preserved
all the way to the HTTP status code. And `status` is reported honestly to the client,
so a `PARTIAL` module announces itself as partial rather than presenting degraded
output as complete.

### 7.4 Deployment

```
            Internet
               │ 443
        ┌──────▼──────┐
        │   Caddy     │  TLS termination, automatic certificates
        └──────┬──────┘
               │
        ┌──────▼──────┐
        │ nginx (web) │  static assets; proxies /api same-origin
        └──────┬──────┘
               │
        ┌──────▼──────┐     ┌───────────┐
        │  API        │────▶│  Redis    │  rate limiting
        │  (uvicorn)  │     └───────────┘
        └──────┬──────┘
               │
        ┌──────▼──────┐
        │ PostgreSQL  │
        └─────────────┘
```

The `/api` proxy is same-origin deliberately: it removes cross-origin credential
handling from the browser entirely rather than configuring CORS around it.

---

## 8. Data model

### 8.1 Entities

Sixteen tables. The fields listed are those that carry design decisions, not the
full column list.

**`Store`** — a branch. `npi` and `source_name` are populated only for records that
came from the NPPES registry, and `from_the_registry()` is exactly the test
`bool(npi and source_name)`. Real data mode filters on it. `latitude`/`longitude`
may be null; an ungeocoded store is excluded from distance ranking rather than placed
at a default coordinate.

**`User`** — `role` is one of `pharmacist`, `technician`, `admin`; `store_id` is the
home branch.

**`Supplier`** — `lead_time_days` and `minimum_order_quantity`. Lead time is the
number that days-of-supply is measured against everywhere in the system.

**`Drug`** — `ndc`, name, strength, form, `controlled_schedule`, `pharm_classes`
(from openFDA), and the NADAC fields: `nadac_per_unit`, `nadac_pricing_unit`,
`nadac_effective`. The effective date is stored because a price without a date is an
assertion with no shelf life.

**`Batch`** — a lot: `lot_number`, `expiry_date`, `quantity_on_hand`, `store_id`,
`quarantined`. **`quantity_on_hand` is a cached projection of the ledger**, not the
source of truth.

**`InventoryTxn`** — the ledger. `reason` is one of `receipt`, `dispense`,
`adjustment`, `waste_expired`, `return`. Append-only.

**`Customer`**, **`Prescription`**, **`Fill`**, **`DispenseEvent`** — `Fill.status`
is the seven-state enum; `DispenseEvent` names the `Batch` it came from and carries a
`voided` flag.

**`PurchaseOrder`** / **`PurchaseOrderLine`** — `status` is `draft`, `submitted`,
`partial`, `received`, `cancelled`.

**`Alert`** — `kind`, `severity`, `dedupe_key`, `payload_json`, `acknowledged_at`.

**`Recall`**, **`AuditLog`**.

### 8.2 The two invariants the model exists to protect

**Invariant 1 — the ledger is the truth.**

```
Batch.quantity_on_hand == Σ InventoryTxn.quantity_delta WHERE batch_id = Batch.id
```

The cached figure exists for query speed. It is reconstructible at any time, and the
test suite reconstructs it.

**Invariant 2 — a dispense names its lot.**

Every `DispenseEvent` carries `batch_id`, not merely `drug_id`. Without it, a
cancellation could not return units to the lot they came from, and the expiry date of
returned stock would be lost — the units would become immortal, outliving the batch
they were part of.

### 8.3 Time

`models.today()` returns the current **UTC** date.

This exists because `date.today()` returns the machine's local date while every
timestamp in the system is UTC. West of UTC, during the evening hours, the local day
is already the previous day — so any query bounded by "the end of today" silently
dropped rows for several hours each day. The function is used at approximately twenty
call sites, and its regression test forces timezones with `TZ` and `tzset()` rather
than waiting for the evening.

### 8.4 Migrations

Five Alembic migrations. Two were written by hand rather than autogenerated, because
autogenerate emits non-nullable columns with no server default, which fails against a
populated table.

---

## 9. Module specifications

Each module below is given the categories from the design assignment that apply to
it. Not every category is meaningful at every level, and where one is not, it is
omitted rather than padded.

---

### 9.1 `services/inventory.py` — the stock ledger

**Abstract.** Provides every operation that changes or reads physical stock: what is
on hand, which lots may be picked, receiving, dispensing, returning, and writing off
expired stock. Every stock figure anywhere in the system ultimately comes from here.

**Design.** Two ideas carry the module.

*The ledger is append-only.* No operation edits a past transaction. A correction is a
new transaction; a cancellation is a `return`; expiry is a `waste_expired`. The
history is therefore complete and auditable by construction rather than by policy.

*Picking is first-expiry-first-out.* `pickable_batches` returns lots ordered by
expiry date ascending, excluding quarantined lots and lots with zero quantity.
`dispense` walks that list taking what it can from each lot in turn. The alternative
— picking from whichever lot is largest, or most recent — causes short-dated stock to
accumulate behind long-dated stock and expire unnoticed.

**Exports**

| Function | Contract |
|---|---|
| `on_hand(session, drug_id, store_id)` | Total units of a drug at a branch |
| `on_hand_by_store(session, drug_id)` | Units per branch for a drug |
| `pickable_batches(session, drug_id, store_id)` | Lots ordered by expiry, excluding quarantined and empty |
| `receive_stock(session, …, lot_number, expiry_date, quantity)` | Creates or updates a batch; writes a `receipt` |
| `dispense(session, drug_id, store_id, quantity)` | FEFO pick; returns `(dispensed, shortfall, events)` |
| `return_to_stock(session, dispense_event)` | Returns units **to the originating lot**; writes a `return` |
| `write_off_expired(session, store_id)` | Writes `waste_expired` for lots past expiry |
| `price_for(session, drug_id, store_id)` | Branch price where set, else the drug's default |

**Imports.** `models` only. This module has no dependency on any other service, which
is what allows it to sit at the bottom of the integration order.

**Pre- and post-conditions**

`dispense`:
- *Pre:* `quantity > 0`; `store_id` is a real branch.
- *Post:* Σ dispensed over the returned events equals `dispensed`; `dispensed +
  shortfall == quantity`; every touched batch's `quantity_on_hand` equals its ledger
  sum; no touched batch is negative; no quarantined batch is touched.

`receive_stock`:
- *Pre:* `lot_number` non-empty; `expiry_date` in the future; `quantity > 0`.
- *Post:* a batch with that lot exists at that store with the quantity added; one
  `receipt` transaction exists.

`return_to_stock`:
- *Pre:* the event is not already voided.
- *Post:* the originating batch's quantity is restored; the batch's expiry is
  unchanged; one `return` transaction exists; the event is marked voided.

**Error handling**

| Condition | Behaviour |
|---|---|
| `quantity <= 0` | `ValueError` |
| Expiry in the past on receipt | `ValueError` |
| Lot number empty on receipt | `ValueError` |
| Insufficient stock on dispense | **Not an error** — returns a shortfall |
| All lots quarantined | Shortfall equal to the full request |

**Test cases**

1. FEFO order is respected across three lots with different expiries
2. A quarantined lot is skipped even when it expires soonest
3. A dispense spanning two lots produces two events summing to the quantity
4. Insufficient stock yields a shortfall, not an exception
5. `quantity_on_hand` equals the ledger sum after an arbitrary sequence of operations
6. A return restores the originating lot and preserves its expiry
7. A returned unit cannot be returned twice
8. Expired write-off does not touch unexpired lots

**Side effects.** Writes `InventoryTxn` rows and mutates `Batch.quantity_on_hand`.
No I/O beyond the database.

---

### 9.2 `services/fills.py` — the fill workflow

**Abstract.** Owns the lifecycle of a prescription fill from acceptance to collection
or cancellation, and enforces who may perform each transition.

**Design.** The module is a state machine with a single `_transition` function
through which every status change passes. Transitions are legal or they are refused;
there is no path that sets a status directly.

```
                    ┌──────────────────────────────────────┐
                    │                                      │
   create_fill      ▼                                      │
        │      ┌─────────┐   pull_stock   ┌──────────────┐ │
        └─────▶│ queued  │───────────────▶│ in_progress  │ │
               └────┬────┘                └──────┬───────┘ │
                    │                            │         │
                    │  (no stock)                │ pull    │
                    │                            ▼         │
                    │              ┌───────────────────────┴──┐
                    │              │ awaiting_verification    │
                    │              └───┬──────────────┬───────┘
                    │         verify   │              │ reject
                    │                  ▼              │
                    │             ┌─────────┐         │
                    │             │  ready  │         │
                    │             └────┬────┘         │
                    │       hand_over  │              │
                    │                  ▼              │
                    │           ┌────────────┐        │
                    │           │ picked_up  │        │
                    │           └────────────┘        │
                    ▼                                 │
               ┌──────────┐◀──────────────────────────┘
               │ on_hold  │
               └────┬─────┘
                    │  cancel (any state but ready/picked_up)
                    ▼
              ┌───────────┐
              │ cancelled │
              └───────────┘
```

Three rules the machine exists to enforce, and the reasoning behind each:

**1. Stock commits when it is physically pulled.** Not at acceptance, not at
collection. If stock decremented at acceptance, the shelf and the system would
disagree for every prescription never collected — which is a large number.

**2. Whoever pulled it cannot silently verify it.** `verify` takes an explicit
`self_check` flag. A pharmacist who pulled the stock may still verify, because a lone
pharmacist on a Sunday shift is a real situation — but the action is recorded as a
self-check rather than passing as an ordinary verification.

**3. A short shelf part-fills rather than failing.** The customer gets what is there;
the balance is owed; the remainder queues as its own fill when stock lands.

**Exports**

| Function | Contract |
|---|---|
| `create_fill(session, prescription_id, store_id)` | New fill in `queued` |
| `pull_stock(session, fill_id, user)` | FEFO dispense; partial allowed; → `awaiting_verification` or `on_hold` |
| `verify(session, fill_id, user, self_check)` | Pharmacist only; → `ready` |
| `reject(session, fill_id, user, reason)` | Reason required; returns the fill |
| `hand_over(session, fill_id, user)` | `ready` → `picked_up` |
| `cancel(session, fill_id, user, reason)` | Returns stock to lots, voids events, hands back the refill |
| `owed_balance_fill(session, fill_id)` | Raises the outstanding balance as a new queued fill |
| `queue_view(session, store_id)` | The five lanes |

**Imports.** `services.inventory` for all stock movement; `models`.

**Pre- and post-conditions**

`verify`:
- *Pre:* fill is `awaiting_verification`; `user.role` ∈ {pharmacist, admin}; if
  `user` pulled this fill then `self_check` is true.
- *Post:* status `ready`; verifier and timestamp recorded; `self_check` persisted.

`cancel`:
- *Pre:* status ∉ {`picked_up`, `cancelled`}.
- *Post:* every non-voided dispense event is returned to its originating lot with
  expiry preserved and then voided; the refill is handed back; status `cancelled`;
  reason stored; **no `InventoryTxn` row is deleted**.

**Error handling**

| Condition | Behaviour |
|---|---|
| Illegal transition | `ValueError` naming both states |
| Technician attempts `verify` | `PermissionError`, refused in the service layer |
| Puller verifies without `self_check` | Refused; the caller must assert it explicitly |
| `reject` or `cancel` without a reason | Refused |
| No stock on pull | → `on_hold` with a stock reason; not an exception |

**Test cases**

1. The full happy path reaches `picked_up`
2. A technician verifying is refused
3. A pharmacist verifying their own pull without `self_check` is refused
4. The same with `self_check` succeeds and is recorded as one
5. A partial pull produces an owed balance
6. The owed balance raises a new queued fill of exactly the shortfall
7. Cancel restores stock to the originating lot with expiry intact
8. **A cancelled fill is excluded from demand history** — the forecaster must not see it
9. Cancelling a picked-up fill is refused
10. A stock hold releases on receipt; a clinical hold does not

**Side effects.** Writes fills, dispense events and inventory transactions.

---

### 9.3 `services/purchasing.py` — ordering

**Abstract.** Turns forecast demand into suggestions, suggestions into orders, and
orders into stock on the shelf.

**Design.** Four stages, with a person between the second and third.

```
forecast ──▶ suggestion ──▶ draft ──▶ submitted ──▶ received
                                                       │
                     fills held for stock release ◀────┘
```

**A suggestion is not an order.** The forecaster proposes and a human commits, and
each suggestion carries the backtest confidence of the forecast that produced it, so
a low-confidence recommendation is visibly low-confidence at the moment money is
committed — which is the only moment that information matters.

**Receiving requires a lot number and an expiry per line.** This is the module's
hardest rule. Units without them cannot participate in FEFO picking, expiry
projection or a recall, which makes them worse than useless on the shelf: they occupy
space while being untrackable.

**Exports**

| Function | Contract |
|---|---|
| `suggestions(session, store_id)` | Drugs below reorder point with quantity, lead time, confidence |
| `create_order(session, store_id, supplier_id, lines)` | New `draft` |
| `submit(session, order_id, user)` | `draft` → `submitted` |
| `receive(session, order_id, lines)` | Requires lot + expiry per line; → `received` or `partial` |
| `release_held_fills(session, drug_id, store_id)` | Releases **stock** holds only |
| `cancel(session, order_id, reason)` / `close_short(session, order_id, reason)` | Reason required |

**Imports.** `services.inventory` for receipt; `ai.forecasting` for demand;
`services.fills` for hold release.

**Pre- and post-conditions**

`receive`:
- *Pre:* order is `submitted` or `partial`; every line has a lot number and a future
  expiry; quantities > 0.
- *Post:* a `receipt` transaction per line; batches created or updated with the
  supplied lot and expiry; order status `received` or `partial`; **stock-held fills
  for the received drugs released; clinical-held fills untouched**.

**Error handling**

| Condition | Behaviour |
|---|---|
| Line missing lot or expiry | Refused, naming the line |
| Expiry in the past | Refused |
| Receiving a `draft` | Refused |
| Quantity above ordered | Refused, naming the outstanding quantity |

**Test cases**

1. A suggestion appears for a drug below its reorder point
2. No suggestion for a drug comfortably above it
3. Receiving without a lot number is refused
4. Receiving with a past expiry is refused
5. Receiving creates a batch with the supplied lot and expiry
6. A partial receipt leaves the order `partial`
7. Receiving releases a stock-held fill
8. **Receiving does not release a clinically-held fill**
9. `close_short` finalises an order with outstanding lines

**Side effects.** Writes orders, batches, transactions; changes fill statuses.

---

### 9.4 `ai/forecasting.py` — demand forecasting

**Abstract.** Produces a daily demand series for a drug, projects it forward, and
reports how well that projection has historically performed.

**Design.** Holt's linear method with a damped trend and a day-of-week seasonal
index.

*Why damping.* Undamped Holt extrapolates a trend indefinitely, which for pharmacy
demand produces absurd projections from short runs.

*Why day-of-week.* Pharmacy demand has a strong weekly shape — Monday is not
Saturday — and a model without it misreads that shape as trend.

*Why a backtest.* A forecast with no error estimate invites misplaced confidence. A
rolling-origin backtest compares the model against a **seasonal-naive baseline**
(this day last week) on held-out history. When the model loses to that baseline, the
suggestion says so. The baseline matters: beating a flat mean is easy, and beating
last Tuesday is the test that counts.

**The critical input decision.** `daily_demand` clamps its end date to the **last
complete day**:

```python
def daily_demand(session, drug_id, store_id=None, end=None,
                 include_partial_day=False) -> pd.Series:
    end = end or today()
    if not include_partial_day:
        end = min(end, today() - timedelta(days=1))
```

The clamp outranks an explicitly supplied `end`, deliberately, because all five
production callers pass today's date and would otherwise include a partial day.

This matters more than it looks. A partial final day appears as a trailing near-zero,
and Holt reads a trailing run of zeros as a downward trend. Measured on real seeded
data: a four-day projection of **40.0** units with no trailing zeros becomes **25.3**
with one, **14.4** with two, **6.5** with three. Two purchasing tests had been passing
on 25.3 against a threshold of 20 — always one quiet day from failing, and never once
saying so.

**Known weakness, recorded rather than hidden.** 40 → 25.3 from a *single* genuine
zero-demand day is too much movement. The damping parameter is too aggressive. This
is documented, not fixed, and appears in the Final Project Evaluation.

**Exports:** `daily_demand`, `backtest`, and the registered `ForecastModule`.

**Imports.** `models`, `pandas`.

**Pre- and post-conditions.** *Pre:* the drug exists. *Post:* the series index is
contiguous daily dates with no gaps — days with no dispensing are zeros, not missing
entries, because a gap and a zero mean different things to a forecaster. Voided
events are excluded.

**Error handling.** Insufficient history produces a forecast with low reported
confidence rather than a refusal. A drug never dispensed produces an all-zero series
rather than an empty one.

**Test cases**

1. A cancelled fill is excluded from demand history
2. The series excludes today unless `include_partial_day=True`
3. The clamp holds even when `end=today()` is passed explicitly
4. Day-of-week seasonality is detected in a synthetic weekly series
5. The backtest reports losing to the seasonal-naive baseline when the model does
6. A contiguous index with zero-filled quiet days

**Side effects.** None. Read-only, and the only module in the system that is purely
functional over the database.

---

### 9.5 `ai/queries.py` and `ai/assistant.py` — the assistant

**Abstract.** Answers natural-language questions about live data, without allowing a
language model to touch the database.

**Design.** `queries.py` is a **security boundary** rather than a convenience layer.
It defines eight read-only queries, each with a parameter schema, a role list and a
`touches_phi` flag. Bounds are constants: `MAX_ROWS = 50`, `DEFAULT_ROWS = 20`,
`MAX_DAYS = 365`.

`assistant.py` is a planner over that whitelist. It may take at most three steps
(`MAX_STEPS = 3`). It chooses a query name and parameters; it cannot author SQL and
cannot reach the ORM.

The execution path:

```python
def execute(session, user, name, raw_params, *, store_id, audit=None):
    query, params = validate(name, raw_params)        # 1. shape and clamp
    if user.role not in query.roles:                  # 2. role gate
        raise QueryDenied(f"{query.name} needs a pharmacist account.")
    if query.touches_phi and audit is not None:       # 3. audit before reading
        audit(session, user, f"assistant:{query.name}", "customer", ...)
    rows = query.run(session, store_id, **params)     # 4. execute, store-scoped
```

Four properties in order, and the order matters: validation precedes authorisation
precedes audit precedes execution. The audit entry is written **before** the read, so
a failure during the read still leaves a record that the attempt was made.

**The patient-data rule.** Rows from a `touches_phi` query are returned to the
screen but marked `visible_to_model=False`. The planner is told that a patient query
ran and how many rows it produced — never their contents. When such a query has run,
the planner's own closing prose is **discarded** and the summary is regenerated from
non-patient context only:

```python
if refusal:          prose = None
elif touched_phi:    prose = planner.summarize(question, visible) if visible else None
elif planner_text:   prose = planner_text
elif visible:        prose = planner.summarize(question, visible)
else:                prose = None
```

The model helps the user *reach* patient data; it never reads it.

**Degradation.** `Planner` is a Protocol. `AnthropicPlanner` calls the API over
httpx; tests use a `ScriptedPlanner`. With no API key, `/ask` returns 503 with an
explanatory message while `/query` — direct invocation of the same whitelist —
continues to work. `meta()` reports the module as `IMPLEMENTED` or `PARTIAL`
according to whether a key is configured, so the client is told the truth about what
it is talking to.

**Exports:** `validate`, `execute`, `tool_schemas`, `available_queries`,
`AnthropicPlanner`, `ScriptedPlanner`.

**Error handling**

| Condition | Behaviour |
|---|---|
| Unknown query name | `QueryUnknown`, listing valid names |
| Parameter of the wrong type | `QueryInvalid`, naming the parameter |
| Row count above `MAX_ROWS` | Silently clamped |
| Day window above `MAX_DAYS` | Silently clamped |
| Role not permitted | `QueryDenied` naming the requirement |
| Planner exceeds `MAX_STEPS` | Halted; partial results returned with a note |
| No API key | 503 on `/ask`; `/query` unaffected |

**Test cases**

1. Every whitelisted query executes with valid parameters
2. An unknown name is rejected
3. Parameters above the maxima are clamped, not refused
4. A technician is denied both PHI queries
5. A pharmacist is allowed and an audit row is written
6. Patient rows are absent from the model's context
7. The planner's prose is discarded when a PHI query ran
8. A scripted refusal produces a refusal, not a fabricated answer
9. With no planner configured, direct queries still work

**Side effects.** Audit rows only. No query in the whitelist writes anything else.

---

### 9.6 `ai/recall.py` — recall matching

**Abstract.** Matches held lots against the openFDA enforcement feed and quarantines
what matches.

**Design.** Three stages: fetch notices; normalise NDCs to the 9-character
labeler-plus-product key; parse lot codes from free-text notice bodies.

The third stage is where the design decision lives. Recall notices describe affected
lots in prose, and that prose is not machine-readable in general. The module
therefore produces **three** outcomes, not two:

| Outcome | Action |
|---|---|
| Lot code parsed and matches | **Quarantine** the batch; critical alert |
| Lot code parsed, no match | No action |
| Lot code **unparseable** | **Alert for a pharmacist to read it by hand**; no quarantine |

Guessing in either direction causes harm — over-quarantine destroys sellable stock,
under-quarantine leaves recalled product on the shelf — and a parser that cannot read
a lot code is not the right thing to choose between them.

**Feed failure.** If the feed cannot be read, the result carries `checked=None` and
an error string, and the interface prints "Recalls were not checked: *reason*". It
never prints "0 recalls". This is the single clearest instance of the system's
governing rule.

**Imports.** `services.ndc` for normalisation; `services.alerts`; `httpx`.

**Test cases**

1. A matching NDC and lot code quarantines the batch
2. A matching NDC with an unparseable lot code alerts without quarantining
3. A notice mentioning all lots of a product quarantines all held lots of it
4. A feed error yields `checked=None`, never zero
5. Re-running does not duplicate alerts (dedupe key)

**Side effects.** Sets `Batch.quarantined`; writes alerts and recall records.

---

### 9.7 `services/allergy.py` and `ai/clinical.py` — clinical checks

**Abstract.** Allergy conflicts, adherence, and duplicate therapy, computed at the
point of verification.

**Design.** The allergy module carries the system's rule in its clearest form:

```python
@property
def is_clear(self) -> bool:
    return (not self.conflicts
            and not self.unevaluated
            and bool(self.checked or self.set_aside))
```

Three conditions for `clear`. Nothing conflicted; nothing was left uninterpreted;
and **something was actually examined**. A customer whose allergy list is a single
term the module cannot interpret produces `unknown`, never `clear` — the absence of a
found conflict is not the presence of a performed check.

`set_aside` holds terms that are recognised but are not drug classes — latex, NKDA.
They are not conflicts and they are not failures to interpret, and conflating them
with either would be wrong in a different direction each time.

Adherence is proportion of days covered. **When days-supply data is missing it
returns `None`, never `0.0`.** Zero is a claim about a patient; `None` is a statement
about the data.

**Not implemented, deliberately:** drug-drug interaction severity. The verification
screen says so in text. The reasoning is in section 2.4.

**Test cases**

1. A conflicting class yields `conflict`
2. An uninterpretable term yields `unknown`, not `clear`
3. Latex alone yields `clear` via `set_aside`
4. No allergies on file yields `none_on_file`, distinct from `clear`
5. Missing days-supply yields no adherence value
6. Extended-release and immediate-release are not treated as duplicates

---

### 9.8 `services/reference_data.py` — federal data import

**Abstract.** Parses NPPES, openFDA and CMS NADAC data into the system's own
entities.

**Design.** Two decisions dominate.

**URLs are discovered, not constructed.** The NADAC importer queries the CMS
metastore catalogue for the dataset by title and reads the current file's URL from
the result, falling back to the previous year in January and raising a `LookupError`
naming every year it tried. An earlier version constructed a plausible-looking
undated "latest" URL, which does not exist and returned 404 on first run. The lesson
is recorded in the Final Project Evaluation: a URL you constructed is a hypothesis,
not an address.

**Real business names are kept out of street addresses.** NPPES address line 1
sometimes contains the business name — `"101 RX Pharmacy Inc, 9718 101ST Ave"`.
`_strip_business_name` removes it by detecting business tokens after stripping
punctuation. A record that cannot be cleaned is **dropped from the import** rather
than displayed, because a real business name above an invented price is a lie with
that business's name on it.

**Test cases**

1. A business name is stripped from an address line
2. A business token followed by a comma is still matched
3. An uncleanable record is dropped rather than imported
4. NADAC URL discovery falls back to the previous year
5. Discovery failure names every year attempted
6. NDC normalisation maps 10- and 11-digit forms to the same 9-character key

---

### 9.9 Supporting modules

**`services/geo.py`** — `haversine_miles` and `bounding_box`. The bounding box
pre-filters candidates in SQL before exact distance is computed in Python, which
keeps the public query inside its latency budget. An ungeocoded store is excluded
from ranking rather than placed at a default coordinate, because a store at (0, 0) is
in the Gulf of Guinea and would rank first for nobody.

**`services/ndc.py`** — NDC and lot-code normalisation. `normalize_ndc` reduces any
published form to the 9-character labeler-plus-product key; `extract_lot_codes` and
`mentions_all_lots` parse recall prose.

**`services/alerts.py`** — `upsert_alert` with de-duplication on `dedupe_key` among
unacknowledged alerts, so a nightly job does not spam the queue.

**`services/ratelimit.py`** — Redis fixed-window limiting; `client_identity` derives
the caller from `X-Forwarded-For` with the proxy chain accounted for.

**`api/routes/public.py`** — the public surface. `DATA_MODES`, `resolve_mode`,
`from_the_registry`, `store_identity`, `acquisition_price`,
`availability_bucket`. Three invariants are stated at the top of the file and
enforced through it: bands not counts; no controlled-substance locations; no path to
the customer table.

---

## 10. Interface contracts

The Final Project Evaluation records that **every expensive defect in this project
sat at a module boundary**. The contracts below are the specification of those
boundaries, written in the form that would have prevented them.

| Boundary | Contract |
|---|---|
| `fills` → `inventory` | `dispense` returns `(dispensed, shortfall, events)`. A shortfall is a normal outcome and `fills` must handle it as a partial fill. Each event names its batch. |
| `inventory` → `models` | `Batch.quantity_on_hand` is written only by this module. Nothing else may mutate it. |
| `purchasing` → `forecasting` | `daily_demand` returns a contiguous daily series ending at the **last complete day**. The caller must not supply today's date expecting it to be included. |
| `forecasting` → `models` | Voided dispense events are excluded. A cancelled fill is not demand. |
| `purchasing` → `fills` | `release_held_fills` releases **stock** holds only. Clinical holds are outside its remit. |
| `recall` → `inventory` | Quarantine is a flag on the batch. `pickable_batches` must honour it; no other module reads it. |
| `assistant` → `queries` | The planner supplies a name and parameters. It never receives a session, an ORM object, or a PHI row. |
| `queries` → `audit` | The audit row is written **before** the read. |
| `public` → everything | The public surface may call `catalog`, `inventory` and `geo`. It may not reach `Customer`, `Fill`, `Prescription` or `DispenseEvent` on any path. |
| `api` → `services` | Routers may not contain business rules. Any rule in a router is in the wrong layer. |
| Everything → `models.today()` | Never `date.today()`. The system's clock is UTC. |

---

## 11. Error handling philosophy

### 11.1 The three kinds of negative result

Most systems have two: success and failure. This one has three, and keeping them
distinct is the central design discipline.

| Result | Meaning | Example |
|---|---|---|
| **Found nothing** | The check ran; there is nothing to report | "0 recall notices matched your lots" |
| **Could not check** | The check did not run | "Recalls were not checked: feed timed out" |
| **Failed** | Something is broken | HTTP 500 |

Collapsing the second into the first is the specific failure this system is built to
avoid, because it is invisible: the screen looks identical, and the reader concludes
something false with no indication that they have.

### 11.2 Where each appears

| Module | "Could not check" is expressed as |
|---|---|
| Recall | `checked=None` plus an error string |
| Allergy | `state == "unknown"`, with `unevaluated` listing the terms |
| Adherence | `None`, never `0.0` |
| Forecasting | Confidence from backtest, surfaced on every suggestion |
| Geocoding | Store excluded from ranking |
| AI module registry | `NotImplementedYet` → HTTP 501, never an empty 200 |
| Assistant | Explicit refusal naming capabilities |

### 11.3 Error handling by layer

**Data layer:** constraints and migrations. Failures are exceptions.

**Service layer:** domain errors as typed exceptions — `ValueError` for invalid
input, `PermissionError` for role violations, `QueryDenied`/`QueryUnknown`/
`QueryInvalid` for the assistant. Business-normal outcomes — a shortfall, an
uninterpretable allergy, an unreadable feed — are **return values, not exceptions**.
This distinction is deliberate: an exception means something is wrong, and a short
shelf is not wrong.

**API layer:** maps domain exceptions to status codes. `ValueError` → 400;
`PermissionError` → 403; `NotImplementedYet` → 501; missing planner → 503; rate limit
→ 429. Detail is structured, not stringified.

**Interface:** displays the structured detail. An unknown is rendered as an unknown,
with a visual treatment distinct from both a success and a failure.

---

## 12. Use case realization

### 12.1 Primary use case — fill a prescription

**Actors:** technician, pharmacist · **Precondition:** a prescription is queued

| # | Actor | System |
|---|---|---|
| 1 | Technician opens the queue | Five lanes, branch-scoped |
| 2 | Selects a waiting fill | Customer, drug, quantity, allergy flag |
| 3 | Presses **Pull stock** | FEFO pick; `dispense` rows; → awaiting verification |
| 4 | — | *If short:* partial fill, owed balance recorded |
| 5 | Pharmacist presses **Run checks** | Allergy state, adherence, duplicates, and the interaction disclaimer |
| 6 | Presses **Verify** | Role checked; self-check detected and labelled; → ready |
| 7 | Customer arrives; **Hand over** | → picked up |
| 8 | *If short:* **Queue the N owed** | New queued fill for the balance |

**Alternate — allergy conflict.** At 5 the state is `conflict`; the pharmacist
presses **Send back** with a reason; the fill returns and the reason is stored.

**Alternate — uninterpretable allergy.** At 5 the state is `unknown`. This is the
case the design exists for: the pharmacist is told the system could not interpret the
term, rather than being told the patient is clear.

**Alternate — cancellation.** Units return to their originating lots with expiry
intact, events are voided, the refill is handed back, and the fill is excluded from
demand history.

### 12.2 Activity diagram — receiving a shipment

```
          ┌─────────────────┐
          │ Order submitted │
          └────────┬────────┘
                   ▼
          ┌─────────────────┐
          │ Shipment lands  │
          └────────┬────────┘
                   ▼
        ┌──────────────────────┐
        │ Enter qty, lot,      │
        │ expiry for each line │
        └──────────┬───────────┘
                   ▼
              ╱─────────╲          no    ┌──────────────────┐
             ╱ Lot AND   ╲───────────────▶│ Refuse the line, │
             ╲ expiry?   ╱                │ naming what is   │
              ╲─────────╱                 │ missing          │
                   │ yes                  └──────────────────┘
                   ▼
              ╱─────────╲          no    ┌──────────────────┐
             ╱ Expiry in ╲──────────────▶│ Refuse the line  │
             ╲ future?   ╱               └──────────────────┘
              ╲─────────╱
                   │ yes
                   ▼
        ┌──────────────────────┐
        │ Create/update batch  │
        │ Write receipt txn    │
        └──────────┬───────────┘
                   ▼
              ╱─────────╲         no     ┌──────────────────┐
             ╱ All lines ╲───────────────▶│ Order → partial  │
             ╲ received? ╱                └──────────────────┘
              ╲─────────╱
                   │ yes
                   ▼
        ┌──────────────────────┐
        │ Order → received     │
        └──────────┬───────────┘
                   ▼
        ┌──────────────────────────────────┐
        │ Release fills held for STOCK     │
        │ reasons on these drugs.          │
        │ Clinical holds are NOT released. │
        └──────────────────────────────────┘
```

---

## 13. Modification and management

### 13.1 What is easy to change

**Adding an intelligence module.** Subclass `AIModule`, implement `run`, call
`register`. The API exposes it generically. No router changes.

**Adding an assistant query.** Add a `Query` to the whitelist with its parameter
schema, role list and `touches_phi` flag. Validation, clamping, role gating and
auditing apply automatically.

**Adding an alert kind.** Extend `AlertKind`; `upsert_alert` handles the rest.

**Adding a theme.** A block of CSS custom properties. Palette and density are
independent axes.

### 13.2 What is hard to change, and why

**The ledger invariant.** Every stock figure derives from it. Changing it means
changing everything that reads stock, which is most of the system. This is intended:
it is the decision the design is built on, and it should be expensive to reverse.

**The fill state machine.** Adding a state means auditing every transition and every
query that filters on status.

**The public surface's restrictions.** Easy to change in code, and deliberately
hard to change in process. The three invariants are stated at the top of
`public.py` as prose, so a change to them is visibly a change of policy rather than
a change of implementation.

### 13.3 Management questions

**Who maintains what.** One developer; see the Final Project Evaluation for an honest
account of what that cost. In an organisation, the natural ownership split follows
the layers: data and inventory, fulfilment, intelligence, interface.

**How changes are recorded.** One commit per change, with a message that states what
was wrong rather than what was edited. The log is readable as a defect record.

**How the schema evolves.** Alembic only. After the first migration landed, deleting
the database stopped being an upgrade path.

**What is documented where.** `README.md` for running it; `docs/ARCHITECTURE.md` for
the shape; `docs/DEPLOY.md` for deployment; `docs/USER-MANUAL.md` for use; this
document for specification and design; `docs/TEST-PLAN.md` for verification;
`docs/FINAL-EVALUATION.md` for the retrospective. All of them are in the repository
and versioned with the code they describe.

---

## 14. Appendices

### Appendix A — HTTP endpoints

Fifty endpoints across eleven routers.

| Router | Scope |
|---|---|
| `auth` | Sign in, refresh, current user |
| `stores` | Branch list and selection |
| `catalog` | Drug catalogue and search |
| `stock` | Inventory views, lots, drug detail |
| `fills` | Queue and every fill transition |
| `purchasing` | Suggestions, orders, receipt |
| `customers` | Customer search and detail |
| `alerts` | Alert list and acknowledgement |
| `intelligence` | Module registry, nightly batch, transfers |
| `assistant` | Query catalogue, ask, direct query |
| `public` | Unauthenticated lookup, network summary |

Interactive documentation is generated at `/docs` from the route definitions, so it
cannot drift from the implementation.

### Appendix B — Source layout

```
backend/
  app/
    models.py              16 tables, 6 enums, today()
    api/routes/            11 routers, 50 endpoints
    services/              inventory fills purchasing allergy
                           geo ndc alerts reference_data ratelimit
    ai/                    base forecasting risk recall transfers
                           clinical queries assistant
    import_nadac.py        CMS NADAC importer
    seed.py                demonstration data generator
  alembic/versions/        5 migrations
  tests/                   17 files, 216 test functions, 262 cases
frontend/
  src/
    pages/                 10 screens
    components/            NetworkPulse ForecastChart ThemePicker
                           DataModePicker tristate
    api.ts                 typed client
    theme.css styles.css   4 themes, 2 densities
docs/                      this document and its companions
```

### Appendix C — Measurements

| | |
|---|---|
| Backend application code | 7,962 lines |
| Test code | 3,391 lines, 17 files |
| Frontend | 3,085 lines TS/TSX, 1,538 CSS |
| HTTP endpoints | 50 |
| Database tables | 16 |
| Migrations | 5 |
| Test functions / cases | 216 / 262, all passing |
| Commits | 42 |

### Appendix D — Glossary

**Backtest** — Evaluating a forecast against held-out history to measure its error
before relying on it.

**Damped trend** — A trend term that decays over the projection horizon, preventing
indefinite extrapolation.

**Days of supply** — How long current stock lasts at forecast demand.

**Dedupe key** — The identity of an alert condition; re-running checks updates the
existing alert rather than stacking copies.

**FEFO** — First-expiry-first-out picking.

**Lead time** — Days between submitting an order and stock arriving.

**Lot / batch** — A manufacturing run with its own number and expiry date.

**NADAC** — National Average Drug Acquisition Cost, published weekly by CMS.

**NDC** — National Drug Code.

**NPPES** — The federal registry of healthcare providers.

**PDC** — Proportion of days covered; an adherence measure.

**PHI** — Protected health information.

**Quarantine** — A lot held back from picking pending recall review.

**Reorder point** — The level at which an order should be placed, from projected
demand over lead time plus safety stock.

**Seasonal-naive baseline** — Predicting this day's demand as the same weekday last
week. The benchmark the forecaster must beat to be worth using.

**Voided** — A dispense event cancelled but retained in the audit trail and excluded
from demand history.

---

**Author, editor and sole contributor:** Darryl Carpenter. No outside consultants.
**Source code:** https://github.com/daintegriit/RxOnHand
