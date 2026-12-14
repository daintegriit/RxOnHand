<div class="cover">
<div class="cover-kicker">Document II</div>
<div class="cover-title">Requirements<br>and Specification</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Weeks 3 and 5, due 9 September and 1 October 2026</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

## Contents

- 1. Summary, stakeholders and elicitation
- 2. Functional requirements
- 3. System user interactions
- 4. Feasibility
- 5. Non-functional requirements
- 6. Specification summary

---

## 1. Summary, stakeholders and elicitation

### What the system is

RxOnHand is a real-time pharmaceutical inventory and customer information system for
a small pharmacy chain. It tracks what is on the shelf at every branch, down to the
individual manufacturing lot; it predicts what will run out and when; it manages the
movement of a prescription from acceptance to collection; and it answers questions
about all of it, both for the staff behind the counter and for the member of the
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

### Stakeholders

| Stakeholder | Interest in the system | Kind |
| ------------------- | ------------------------------------ | ------------- |
| Customer / patient | Wants to know whether a medication is in stock nearby, and what it costs, without telephoning each branch | Beneficiary |
| Pharmacy technician | Operates the fill queue daily; carries the cost of any workflow the system makes slower | Operator |
| Pharmacist | Personally accountable for every verification; needs the record to show who did what | Operator, accountable |
| Pharmacy manager | Answerable for stock value, expiry write-off and audit readiness | Operator, procures |
| Wholesaler / supplier | Receives orders; supplies lead times | External party |
| Federal registries | NPPES, openFDA, CMS NADAC, Census geocoder; supply reference data and recall notices | External system |
| Regulator | State board and DEA; constrains what may be shown about controlled substances | Constraining |
| Course instructor | The client for this project: sets the requirements the deliverables are graded against | Client |
| A customer seeking a controlled substance | Opposed in effect: wants availability the system deliberately refuses to publish | Negative |

The negative stakeholder is recorded deliberately. A requirement that serves the
customer in general conflicts with a requirement that protects a pharmacy from
being targeted, and Section 2.4 resolves that conflict in favour of refusal.

### How the requirements were elicited

This project has no external client and no user population to interview, so the
elicitation techniques that depend on one were not available: no interviews, no
questionnaires, no focus groups, no user observation, no ethnography. Saying so
is more useful than implying a consultation that did not happen.

Four techniques were available and were used:

| Technique | How it was applied here |
| ------------------ | ---------------------------------------------------- |
| Document study | Pharmacy practice rules, FEFO handling, DEA scheduling, and the published schemas of NPPES, openFDA, CMS NADAC and the Census geocoder |
| Scenarios and use cases | Each workflow written as a use case with alternate flows before any code; the alternate flows are where most requirements were discovered |
| Prototyping | Screens built and exercised against seeded data; several requirements, notably the owed-balance rule, surfaced only once a fill could actually be run |
| The course brief | The deliverable list and milestone dates in Section 4 are requirements imposed by the client |

The weakness this leaves is recorded rather than concealed: requirements derived
from documents and prototypes have not been validated by anyone who fills
prescriptions for a living. Section 6 states which requirements that affects.

### What needs it satisfies

For the pharmacy, three needs that compound each other:

**Knowing what is actually there.** A pharmacy's inventory figure is wrong the
moment it is maintained as a number someone edits. RxOnHand derives it from an
append-only ledger of physical events, receipts, dispenses, returns, adjustments,
write-offs, so the figure on screen is a consequence of recorded movements rather
than an independent assertion that may or may not match the shelf.

**Knowing what is about to stop being there.** Two different ways stock disappears:
it sells, or it expires. The system projects both, per lot, and raises the two as
distinct alerts because the responses differ, one calls for an order, the other for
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

The system is designed to run on a single modest Linux host, one virtual machine
with 2 GB of memory is sufficient for a twelve-branch chain, or on a developer's
laptop. The deployed configuration runs four containers behind a reverse proxy:
PostgreSQL, Redis, the API process, and a static web server.

Staff use it in a browser at a workstation behind the counter. The public use it on a
phone, which is why the customer lookup is designed phone-first and asks the browser
for the user's location.

It interfaces with four external systems, all of them public federal data sources and
all of them read-only:

| System | Provides |
| ------------------- | ----------------------------------------------------- |
| NPPES (CMS) | The national registry of healthcare providers, including pharmacies |
| openFDA NDC Directory | Drug product records: names, strengths, forms, pharmacologic classes |
| openFDA Enforcement | Recall notices, matched against held lots |
| CMS NADAC | National Average Drug Acquisition Cost, weekly, per product |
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

## 2. Functional requirements

### 2.1 Product scope

**The problem.** An independent pharmacy or small chain has three recurring, costly
problems with inventory, and the three are connected.

*Stockouts* send a customer away empty-handed and often permanently, someone who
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
   and then collected, or not collected, sometimes for weeks, sometimes never. The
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
- Two distinct hold reasons, stock and clinical, released by different events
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
Runway screen opens with three figures, what runs out before an order can land, what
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
Redis for rate limiting. Schema changes go through Alembic migrations, after the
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
- Dispense history is sufficient for forecasting, the seeder generates 330 days, and
  the forecaster reports low confidence rather than refusing when history is thin
- NDC codes in the openFDA directory are stable at the labeler-plus-product level,
  which is the key the system normalises to

**External dependencies**

| Dependency | Failure behaviour |
| --------------------- | --------------------------------------------------- |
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
- **Denied or unavailable:** the page says so and stops. No branch list is shown
  until location is granted and the search retried. Every list this page produces is
  ordered by distance, so an unranked list would invite the customer to read the
  first branch as the nearest one, which is the error this refusal exists to
  prevent.
- **Never:** the system does not ask for, store or accept a typed address. The
  browser's coordinate is used for the request and not persisted.

#### Input: product selection

Selecting a product issues an availability query at a 50-mile radius.

**Output when a branch has it:**

```
Amoxicillin 500 mg capsule
In stock at RxOnHand Clifton -- 3.2 miles away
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
Allergy        CONFLICT -- penicillin (established pharmacologic class)
Adherence      PDC 0.71 over 180 days
Duplicate      None found

Drug interactions are not checked by this system. Verify them separately.
```

Allergy resolves to exactly one of four states:

| State | Meaning |
| -------------- | ---------------------------------------------------------- |
| `conflict` | A recorded allergy matches this product's class |
| `clear` | Something was checked **and** nothing was left uninterpreted |
| `unknown` | At least one recorded allergy could not be interpreted as a drug class |
| `none_on_file` | No allergies recorded for this customer |

`clear` requires both conditions. An allergy term the system cannot map, a recorded
"sulfa" entered in a form it does not recognise, produces `unknown`. Terms that are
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

**Illegal transitions**, pulling an already-verified fill, verifying a cancelled one,
are refused by the service layer with an explanatory message. The state machine is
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
  than useless on the shelf; they occupy space while being untrackable.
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
| ---------------------- | -------------------------------------------------- |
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
run, acknowledging means "seen", not "resolved".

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

**Every access is written to the audit log**, who, which record, when, including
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
| ------------------------- | ------------------------------------ | ----------- |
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

#### Transcript A, a customer checks availability

```
                 RxOnHand -- What do you need to pick up?

  Search:  AMOXICILLIN

                 Amoxicillin 500 mg capsule
                 Amoxicillin 250 mg/5 mL suspension
                 Amoxicillin and Clavulanate 875 mg tablet

  Select:  AMOXICILLIN 500 MG CAPSULE

                 [Browser] RxOnHand wants to know your location.
  Choose:  ALLOW

                 Amoxicillin 500 mg capsule
                 In stock at RxOnHand Clifton -- 3.2 miles away
                 $0.0421 per capsule (NADAC, effective 2026-12-01)

                 Also at:
                   RxOnHand Montclair         6.8 mi   In stock
                   RxOnHand Newark Ironbound  9.1 mi   Low stock

  Search:  OXYCODONE
  Select:  OXYCODONE 5 MG TABLET

                 Stock for controlled medications isn't published.
                 Please call the branch.
```

#### Transcript B, a technician and a pharmacist fill a prescription

```
  Sign in: TECH@RXONHAND.LOCAL / ********

                 Demo system -- every patient, prescription and fill below
                 is synthetic. Not for clinical use.

                 Runway -- Clifton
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
  Choose:  FILL QUEUE  ->  #1182  ->  RUN CHECKS

                 Allergy     CLEAR -- 2 allergies on file, none in this class
                 Adherence   PDC 0.94 over 180 days
                 Duplicate   None found

                 Drug interactions are not checked by this system.
                 Verify them separately.

  Choose:  VERIFY

                 Verified by D. Carpenter, PharmD.
                 Moved to: Ready for pickup.

  Choose:  #1183  ->  RUN CHECKS

                 Allergy     UNKNOWN -- 1 allergy on file could not be
                             interpreted as a drug class: "sulfa drugs?"
                 Adherence   No days-supply recorded; adherence unavailable
                 Duplicate   None found

  Choose:  SEND BACK
  Reason:  CHECK SULFA ALLERGY WITH PATIENT BEFORE DISPENSING

                 Sent back. Reason recorded.
```

Fill #1183 is the transcript's point. Two different kinds of absence, an allergy
that could not be interpreted, and adherence that could not be computed, are both
displayed as absences. Neither is rendered as a pass.

### 3.12 Error handling summary

| Condition | Response |
| ------------------------------- | ----------------------------------------- |
| Search string under 2 characters | Button disabled; no request |
| No product matches | Stated plainly; input retained |
| Location permission denied | Stated plainly; no branch list until location is on |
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

![Figure 1](figures/fig-entities.png){width=6.5in .figimg}

[**Figure 1.** Entity relationships. A dispense event names the batch it came from, not merely the drug.]{.figcap}

Two of these edges are load-bearing and would be easy to get wrong:

**`DispenseEvent` names its `Batch`.** Not just its drug. Without this, a
cancellation cannot return units to the lot they came from, and the expiry date of
returned stock is lost; the units become immortal.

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

Everything else, forecasting, recalls, transfers, clinical checks, the assistant,
the public price lookup, was built on that base and could have been dropped without
the base becoming meaningless.

### 4.3 What is not included, and why

So that reading between the lines does not promise more than was delivered:

| Not included | Why |
| --------------------------- | --------------------------------------------- |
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

**Package A, barcode scanning at receipt and pull.** The data model already carries
lot and NDC; this is an interface and hardware-integration task. Largest practical
gain for a working pharmacy.

**Package B, confidence gating on suggestions.** The backtest already computes
whether the model beats the seasonal-naive baseline; nothing currently acts on it. A
suggestion from a losing model should be suppressed or demoted. Small, and currently
a known weakness.

**Package C, transfer execution.** Transfers are suggested but not executed. The
ledger supports it: a transfer is a paired dispense and receipt with the lot identity
and expiry preserved across branches.

**Package D, wholesaler ordering integration.** Replaces the manual submit step.
Per-supplier work.

**Package E, scheduled job runner.** The nightly checks exist and run on demand;
they are not scheduled. A scheduler and a run history.

**Package F, clinical interaction checking.** Requires licensing; architecturally a
new check alongside the three existing ones.

### 4.5 Retreat order

Had time run short, components would have been dropped in this order, most expendable
first:

1. The assistant, valuable, demonstrative, not operationally essential
2. Themes and density settings
3. Transfer suggestions, the data supports manual inspection
4. Dispensing anomaly detection
5. Recall matching; a pharmacy can read FDA notices by hand
6. Real federal data imports; the seeder would stand alone
7. Clinical checks
8. Forecasting, reorder points could be static thresholds
9. The public lookup

The skeletal system of section 4.2 is not on this list. If it did not work, there was
no project.

---

## 5. Non-functional requirements

### Performance

| Operation | Target | Basis |
| ------------------------- | -------- | --------------------------------------- |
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
append-only by design, roughly 100 bytes per movement, so a branch dispensing 200
prescriptions a day accumulates on the order of 7 MB a year.

### Reliability

**The governing rule.** A check that could not be performed is never reported as a
check that passed. Its instantiations:

| Module | Unknown is reported as |
| ----------------- | ------------------------------------------------------- |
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
| ----------------- | ------------------------------------------------------- |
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
source**, NPPES for pharmacies, openFDA for products and recalls, CMS NADAC for
prices, and everything invented is labelled as invented, on every screen that shows
it.

Part II describes how these requirements are realised: the architecture, the data
model, each module's contract, the interfaces between them, and the error-handling
discipline that carries the governing rule into code.

---

**Author and sole contributor:** Darryl Carpenter. No outside consultants.
**Source:** https://github.com/daintegriit/RxOnHand
