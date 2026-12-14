<div class="cover">
<div class="cover-kicker">Document III</div>
<div class="cover-title">Use Case Realization<br>and Activity Diagrams</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong> — RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong> — RxOnHand</p>
<p><strong>Course</strong> — CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong> — Dr. H. A. Johnson</p>
<p><strong>Institution</strong> — Montclair State University</p>
<p><strong>Milestone</strong> — Week 6, due 8 October 2026</p>
<p><strong>Contributors to this document</strong> — Darryl Carpenter (author and editor)</p>
</div>
</div>

## Contents

1. [Actors](#1--actors)
2. [Use case inventory](#2--use-case-inventory)
3. [Realization: check availability and price](#3--realization-uc-1-check-availability-and-price)
4. [Realization: fill a prescription](#4--realization-uc-2-fill-a-prescription)
5. [Realization: replenish stock](#5--realization-uc-3-replenish-stock)
6. [Realization: respond to a recall](#6--realization-uc-4-respond-to-a-recall)
7. [Realization: ask a question about live data](#7--realization-uc-5-ask-a-question-about-live-data)
8. [State model: the fill](#8--state-model-the-fill)
9. [Traceability](#9--traceability)

---

# 1 · Actors

| Actor | Who they are | What they may do |
|---|---|---|
| **Customer** | A member of the public, unauthenticated, usually on a phone | Search a medication; see availability band, price and distance |
| **Technician** | Pharmacy staff, state-registered, authenticated | Queue, pull and bag fills; view stock, alerts and ordering; cannot verify |
| **Pharmacist** | Licensed, authenticated, personally accountable | Everything a technician may do, plus verification, patient records and patient queries |
| **Administrator** | Manager | Pharmacist abilities plus reference data and cross-branch views |
| **Scheduled checks** | A non-human actor: the nightly batch | Expiry projection, anomaly detection, transfer analysis, recall matching |
| **External registries** | NPPES, openFDA, CMS NADAC, Census geocoder | Supply reference data; never written to |

Two actors are worth separating explicitly, because the system treats them as
different trust domains rather than as different permission levels: the **Customer**
reaches an unauthenticated surface that cannot query the customer table on any code
path, while every staff actor reaches an authenticated surface scoped to one branch.

---

# 2 · Use case inventory

| ID | Use case | Primary actor | Realized in |
|---|---|---|---|
| UC-1 | Check availability and price | Customer | §3 |
| UC-2 | Fill a prescription | Technician, Pharmacist | §4 |
| UC-3 | Replenish stock | Pharmacist | §5 |
| UC-4 | Respond to a recall | Scheduled checks, Pharmacist | §6 |
| UC-5 | Ask a question about live data | Pharmacist, Technician | §7 |
| UC-6 | Review what the checks found | Any staff | Document IV §9.6 |
| UC-7 | Transfer stock between branches | Pharmacist | Suggested only; execution not implemented |
| UC-8 | Sign in and maintain a session | Any staff | Document IV §9.9 |

UC-1 through UC-5 are realized in full below. They were chosen because each one
crosses several modules, and because together they exercise every invariant the
system is built to protect.

---

# 3 · Realization UC-1: check availability and price

**Primary actor** — Customer · **Authentication** — none · **Surface** — `/`

**Precondition.** The drug catalogue has been imported. The customer's browser may
or may not supply a location.

### Main flow

| # | Actor | System |
|---|---|---|
| 1 | Types a medication name, 2–100 characters | Matches brand and generic names; returns up to 20 products |
| 2 | Selects a product | Requests the browser's location |
| 3 | Grants location | Queries availability within a 50-mile radius |
| 4 | — | Returns nearest branch holding it, distance in miles, price with its source and effective date, and other branches in range |

### Alternate flows

**A1 — location denied.** Availability is still returned. Distance is stated as
unavailable rather than silently omitted, so the customer knows the column is
missing rather than assuming there is nothing nearby.

**A2 — nothing within 50 miles.** The system says so and offers to widen the search
to 200 miles. It does not widen silently; a result 180 miles away presented as "the
nearest" would be misleading.

**A3 — controlled substance.** Availability is replaced by a referral to call the
branch, with the reason given. **This occurs regardless of actual stock**, and is a
designed refusal rather than an error path.

**A4 — no match.** "No medication matches that name." The entered text is retained
so it can be corrected rather than retyped.

**A5 — real-data mode.** Only branches carrying both an NPI and a registry source
name are returned. Stock figures and opening hours are absent, because no public
registry publishes either. The count of hidden demonstration branches is reported
rather than silently dropped.

**Postcondition.** Nothing is written. No customer record is read, created or
touched on any path in this use case.

### Activity diagram

```
              ┌──────────────────┐
              │ Enter medication │
              └────────┬─────────┘
                       ▼
                  ╱─────────╲    no    ┌────────────────────────┐
                 ╱ ≥ 2 chars ╲────────▶│ Search disabled        │
                 ╲           ╱         └────────────────────────┘
                  ╲─────────╱
                       │ yes
                       ▼
              ┌──────────────────┐  none  ┌────────────────────────┐
              │ Match products   │───────▶│ "No medication matches"│
              └────────┬─────────┘        └────────────────────────┘
                       ▼
              ┌──────────────────┐
              │ Select a product │
              └────────┬─────────┘
                       ▼
                  ╱─────────────╲   yes   ┌────────────────────────┐
                 ╱  Controlled   ╲───────▶│ Refuse: call the branch│
                 ╲  substance?   ╱        │ Give the reason        │
                  ╲─────────────╱         └────────────────────────┘
                       │ no
                       ▼
                  ╱─────────────╲   no    ┌────────────────────────┐
                 ╱  Location     ╲───────▶│ Availability only;     │
                 ╲  granted?     ╱        │ state distance missing │
                  ╲─────────────╱         └───────────┬────────────┘
                       │ yes                          │
                       ▼                              │
              ┌──────────────────┐                    │
              │ Query 50-mile    │                    │
              │ radius           │                    │
              └────────┬─────────┘                    │
                       ▼                              │
                  ╱─────────────╲   none  ┌───────────▼────────────┐
                 ╱ Any branch    ╲───────▶│ Offer 200-mile search  │
                 ╲ in stock?     ╱        └────────────────────────┘
                  ╲─────────────╱
                       │ yes
                       ▼
              ┌────────────────────────────────┐
              │ Nearest branch, distance,      │
              │ price with source and date,    │
              │ availability as a BAND         │
              └────────────────────────────────┘
```

---

# 4 · Realization UC-2: fill a prescription

**Primary actors** — Technician (pulls), Pharmacist (verifies) · **Surface** —
`/staff/queue`

**Precondition.** A prescription exists, is active and has refills remaining. A fill
is queued against it.

### Main flow

| # | Actor | System |
|---|---|---|
| 1 | Technician opens the queue | Five lanes, scoped to the selected branch |
| 2 | Selects a waiting fill | Customer, drug, quantity, allergy flag |
| 3 | Presses **Pull stock** | Picks first-expiry-first-out across non-quarantined lots; writes a dispense transaction per lot touched; records who pulled; moves to *awaiting verification* |
| 4 | Pharmacist presses **Run checks** | Allergy state, adherence, duplicate therapy, and the interaction disclaimer |
| 5 | Presses **Verify** | Checks role; detects and labels a self-check; moves to *ready* |
| 6 | Presses **Hand over** on collection | Moves to *picked up* |

### Alternate flows

**A1 — insufficient stock.** The fill is **partially filled**: what exists is
dispensed, the shortfall is recorded as owed, and the fill proceeds normally. A
short shelf is an ordinary event, not an error. At collection, **Queue the N owed**
raises the balance as its own queued fill.

**A2 — no stock at all.** The fill moves to *on hold* with a stock reason, which is
the hold type released by a later receipt.

**A3 — technician attempts verification.** Refused in the service layer, with a
message naming the requirement. The interface does not render the control, but the
refusal does not depend on that.

**A4 — the puller verifies.** Permitted, because a lone pharmacist on a Sunday shift
is real — but recorded as a **self-check** rather than passing as an ordinary
verification.

**A5 — allergy conflict or an uninterpretable record.** The pharmacist presses
**Send back** with a required reason. The fill returns rather than advancing, and
the reason is stored.

**A6 — cancellation.** Units return to the lot they came from with the expiry
travelling back; any charged refill is handed back; the dispense events are
**voided, not deleted**. Voided events remain in the audit trail and are excluded
from demand history.

**Postcondition.** Stock on the shelf and stock in the ledger agree. The fill is in a
terminal state, or back in the queue with a recorded reason.

### Activity diagram

```
     ┌──────────┐
     │  queued  │
     └─────┬────┘
           │ Pull stock
           ▼
   ┌───────────────┐        ╱─────────────╲
   │ FEFO pick     │───────▶╱ Enough stock? ╲
   └───────────────┘        ╲               ╱
                             ╲─────────────╱
              ┌─────────────────┬───────────┴──────┐
         none │          partial│                  │ full
              ▼                 ▼                  ▼
      ┌──────────────┐  ┌──────────────┐   ┌──────────────┐
      │ on_hold      │  │ dispense what│   │ dispense all │
      │ (stock)      │  │ exists; owe  │   │              │
      └──────────────┘  │ the balance  │   └──────┬───────┘
                        └──────┬───────┘          │
                               └──────┬───────────┘
                                      ▼
                       ┌──────────────────────────┐
                       │ awaiting_verification    │
                       └────────────┬─────────────┘
                                    │ Run checks
                                    ▼
                    ┌───────────────────────────────┐
                    │ allergy · adherence ·         │
                    │ duplicate therapy             │
                    │ "interactions NOT checked"    │
                    └───────────────┬───────────────┘
                                    ▼
                               ╱─────────╲   no    ┌──────────────┐
                              ╱Pharmacist?╲───────▶│ Refuse       │
                              ╲           ╱        └──────────────┘
                               ╲─────────╱
                                    │ yes
                                    ▼
                               ╱─────────────╲ yes ┌──────────────────┐
                              ╱ Same person   ╲───▶│ Verify as        │
                              ╲ who pulled?   ╱    │ SELF-CHECK       │
                               ╲─────────────╱     │ (recorded)       │
                                    │ no           └────────┬─────────┘
                                    ▼                       │
                             ┌──────────────┐               │
                             │   Verify     │◀──────────────┘
                             └──────┬───────┘
                                    ▼
                             ┌──────────────┐
                             │    ready     │
                             └──────┬───────┘
                                    │ Hand over
                                    ▼
                             ┌──────────────┐    ┌───────────────────────┐
                             │  picked_up   │───▶│ If owed: queue the    │
                             └──────────────┘    │ balance as a new fill │
                                                 └───────────────────────┘
```

---

# 5 · Realization UC-3: replenish stock

**Primary actor** — Pharmacist · **Surface** — `/staff/ordering`

**Precondition.** Dispensing history exists for the drug. A supplier with a lead
time is associated with it.

### Main flow

| # | Actor | System |
|---|---|---|
| 1 | Opens Ordering | Lists every drug at or below its reorder point, with suggested quantity, supplier, cost and the **backtest confidence of the forecast that produced it** |
| 2 | Selects suggestions | Quantity becomes editable; cost recalculates live; selections group by supplier |
| 3 | Creates the order | A **draft** — editable, nothing promised |
| 4 | Submits | Status becomes *submitted*; expected date set from the supplier's lead time |
| 5 | Books in the delivery | Requires quantity, **lot number and expiry per line** |
| 6 | — | Writes a receipt transaction per line; creates or updates batches; sets the order to *received* or *partial*; **releases fills held for stock reasons on those drugs** |

### Alternate flows

**A1 — line missing lot or expiry.** Refused, naming what is missing. Units without
them cannot take part in FEFO picking, expiry projection or a recall.

**A2 — expiry in the past.** Refused.

**A3 — quantity above what was ordered.** Refused, naming the quantity still
outstanding. A line may be received up to what was ordered and no further.

**A4 — short shipment.** Accepted; the order remains *partial*. **Close short**
finalises it when the balance will not arrive.

**A5 — a fill is held for a clinical reason.** It is **not** released by the
receipt. A hold arising from a question for the prescriber has nothing to do with
the wholesaler.

**Postcondition.** Stock is on the shelf with its lot identity and expiry intact.
The order is in a terminal or partial state. Only stock-held fills have moved.

### Activity diagram

```
   ┌────────────────────┐
   │ Forecast per drug  │
   └─────────┬──────────┘
             ▼
        ╱──────────────╲   no   ┌────────────────────────┐
       ╱ stock ≤        ╲──────▶│ Not suggested          │
       ╲ reorder point? ╱       └────────────────────────┘
        ╲──────────────╱
             │ yes
             ▼
   ┌──────────────────────────────┐
   │ Suggest quantity + CONFIDENCE│
   └─────────┬────────────────────┘
             ▼
        ╱──────────────╲   no   ┌────────────────────────┐
       ╱ Human accepts? ╲──────▶│ Nothing happens        │
       ╲                ╱       └────────────────────────┘
        ╲──────────────╱
             │ yes
             ▼
   ┌──────────┐   submit   ┌───────────┐   deliver   ┌──────────────────┐
   │  draft   │───────────▶│ submitted │────────────▶│ Enter qty, lot,  │
   └──────────┘            └───────────┘             │ expiry per line  │
                                                     └────────┬─────────┘
                                                              ▼
                                          ╱───────────────────────────╲
                                         ╱ Lot AND future expiry AND   ╲  no
                                         ╲ qty ≤ outstanding?          ╱───┐
                                          ╲───────────────────────────╱    │
                                                       │ yes                ▼
                                                       ▼          ┌──────────────────┐
                                     ┌──────────────────────┐     │ Refuse, naming   │
                                     │ Receipt txn; batch   │     │ what is wrong    │
                                     │ created with lot     │     └──────────────────┘
                                     └──────────┬───────────┘
                                                ▼
                                   ╱────────────────────╲  no  ┌──────────────┐
                                  ╱ All lines received?  ╲────▶│   partial    │
                                  ╲                      ╱     └──────────────┘
                                   ╲────────────────────╱
                                                │ yes
                                                ▼
                                        ┌──────────────┐
                                        │   received   │
                                        └──────┬───────┘
                                               ▼
                        ┌────────────────────────────────────────────┐
                        │ Release fills held for STOCK on these drugs│
                        │ Clinical holds are NOT released            │
                        └────────────────────────────────────────────┘
```

---

# 6 · Realization UC-4: respond to a recall

**Primary actors** — Scheduled checks (non-human), Pharmacist

**Precondition.** Lots are held with recorded lot numbers. The openFDA enforcement
feed is reachable, or it is not.

### Main flow

| # | Actor | System |
|---|---|---|
| 1 | Checks run | Fetches enforcement notices |
| 2 | — | Normalises every NDC to its 9-character labeler-plus-product key |
| 3 | — | Parses lot codes out of the notice's free text |
| 4 | — | For each held lot, compares product and lot code |
| 5 | — | Quarantines matches; writes a critical alert; records the recall |
| 6 | Pharmacist reviews Alerts | Sees what was quarantined and what needs reading |

### Alternate flows — all three are the point of this use case

**A1 — lot code parsed, no match.** No action. Recorded as checked.

**A2 — lot code cannot be parsed.** **An alert is raised for a pharmacist to read
the notice by hand. The lot is not quarantined.** Over-quarantine destroys sellable
stock; under-quarantine leaves recalled product on the shelf; a parser that cannot
read a lot code is not the right thing to choose between them.

**A3 — the notice names all lots of a product.** Every held lot of that product is
quarantined.

**A4 — the feed is unreachable.** The result carries no count and an error string.
The interface prints *"Recalls were not checked: reason"*. **It never prints "0
recalls."** An outage rendered as a zero converts an unknown into a clean bill of
health.

**Postcondition.** Every held lot is quarantined, cleared, or escalated to a human.
No lot is silently left in an unknown state.

### Activity diagram

```
         ┌─────────────────────┐
         │ Fetch openFDA feed  │
         └──────────┬──────────┘
                    ▼
               ╱─────────╲    no    ┌──────────────────────────────────┐
              ╱ Reachable ╲────────▶│ checked = NONE + reason          │
              ╲           ╱         │ Report "recalls were NOT checked"│
               ╲─────────╱          │ NEVER report zero                │
                    │ yes           └──────────────────────────────────┘
                    ▼
         ┌─────────────────────┐
         │ Normalise NDCs      │
         └──────────┬──────────┘
                    ▼
               ╱──────────────╲   no   ┌──────────────────────┐
              ╱ Product match? ╲──────▶│ Leave alone          │
              ╲                ╱       └──────────────────────┘
               ╲──────────────╱
                    │ yes
                    ▼
               ╱──────────────╲  yes   ┌──────────────────────┐
              ╱ "all lots"     ╲──────▶│ Quarantine every lot │
              ╲ phrasing?      ╱       │ of that product      │
               ╲──────────────╱        └──────────────────────┘
                    │ no
                    ▼
               ╱──────────────╲   no   ┌──────────────────────────────┐
              ╱ Lot code       ╲──────▶│ ALERT for pharmacist review  │
              ╲ readable?      ╱       │ DO NOT quarantine on a guess │
               ╲──────────────╱        └──────────────────────────────┘
                    │ yes
                    ▼
               ╱──────────────╲   no   ┌──────────────────────┐
              ╱ Lot held here? ╲──────▶│ Record; no action    │
              ╲                ╱       └──────────────────────┘
               ╲──────────────╱
                    │ yes
                    ▼
         ┌──────────────────────────────┐
         │ Quarantine lot (unpickable)  │
         │ Critical alert               │
         │ List affected customers      │
         └──────────────────────────────┘
```

---

# 7 · Realization UC-5: ask a question about live data

**Primary actors** — Pharmacist, Technician · **Surface** — `/staff/ask`

**Precondition.** The user is authenticated. A language model may or may not be
configured.

### Main flow

| # | Actor | System |
|---|---|---|
| 1 | Types a question in ordinary language | Passes it to the planner |
| 2 | — | Planner selects a query **by name** from a fixed whitelist of eight and supplies parameters |
| 3 | — | **Validates and clamps** parameters: at most 50 rows, at most 365 days, at most 3 planning steps |
| 4 | — | **Checks the caller's role** against the query's permitted roles |
| 5 | — | If the query touches patient data, **writes an audit row before executing** |
| 6 | — | Executes, scoped to the branch; returns rows |
| 7 | — | Summarises — from non-patient context only |

### Alternate flows

**A1 — technician names a patient query.** Refused by the server, naming the
requirement. The query does not run, so nothing is read.

**A2 — patient query by a pharmacist.** Rows are returned **to the screen** and
marked not visible to the model. The planner is told a patient query ran and how
many rows it produced, never their contents, and its own closing prose is discarded
in favour of a summary generated without them.

**A3 — unknown query name or parameter.** Refused. An unexpected parameter is
**refused, not ignored** — silently ignoring one is the permissive failure that
makes injection possible.

**A4 — no model configured.** The question box returns 503 with an explanation. The
whitelisted queries remain listed and directly invocable by name. The system
degrades to a narrower tool, not a broken screen.

**A5 — no whitelisted query can answer.** An explicit refusal naming what the
assistant can do, rather than a guess.

**Postcondition.** No data outside the whitelist has been read. Every patient access
is in the audit log. No patient row has entered the model's context.

### Activity diagram

```
    ┌────────────────┐
    │ Question typed │
    └───────┬────────┘
            ▼
       ╱──────────╲   no    ┌────────────────────────────────┐
      ╱ Planner    ╲───────▶│ 503 + explanation              │
      ╲ available? ╱        │ Direct queries still available │
       ╲──────────╱         └────────────────────────────────┘
            │ yes
            ▼
    ┌─────────────────────────┐
    │ Planner names a query   │
    │ from the WHITELIST ONLY │
    └───────┬─────────────────┘
            ▼
       ╱──────────────╲   no   ┌──────────────────────────┐
      ╱ Name known?    ╲──────▶│ Refuse, list valid names │
      ╲                ╱       └──────────────────────────┘
       ╲──────────────╱
            │ yes
            ▼
    ┌─────────────────────────┐
    │ Validate params         │
    │ Clamp rows ≤ 50         │
    │ Clamp days ≤ 365        │
    └───────┬─────────────────┘
            ▼
       ╱──────────────╲   no   ┌──────────────────────────┐
      ╱ Role allowed?  ╲──────▶│ Deny — query never runs  │
      ╲                ╱       └──────────────────────────┘
       ╲──────────────╱
            │ yes
            ▼
       ╱──────────────╲  yes   ┌──────────────────────────┐
      ╱ Touches PHI?   ╲──────▶│ WRITE AUDIT ROW FIRST    │
      ╲                ╱       └────────────┬─────────────┘
       ╲──────────────╱                     │
            │ no                            │
            ▼                               ▼
    ┌─────────────────────────────────────────────────┐
    │ Execute, scoped to this branch                  │
    └───────┬─────────────────────────────────────────┘
            ▼
       ╱──────────────╲  yes   ┌────────────────────────────────┐
      ╱ PHI rows?      ╲──────▶│ Rows → SCREEN only             │
      ╲                ╱       │ Model told: a query ran, N rows│
       ╲──────────────╱        │ Model's own prose DISCARDED    │
            │ no               └────────────────────────────────┘
            ▼
    ┌──────────────────────┐
    │ Summarise and return │
    └──────────────────────┘
```

---

# 8 · State model: the fill

Every status change in UC-2 passes through one transition function. There is no path
that sets a status directly, which is what makes the diagram below a specification
rather than a description.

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

**Legal transitions**

| From | To | Trigger | Guard |
|---|---|---|---|
| queued | in_progress / awaiting_verification | `pull_stock` | Stock available, wholly or partly |
| queued | on_hold | `pull_stock` | No stock at all |
| awaiting_verification | ready | `verify` | Pharmacist; self-check asserted if the puller |
| awaiting_verification | on_hold | `reject` | Reason required |
| ready | picked_up | `hand_over` | — |
| on_hold | queued | `release_held_fills` | **Stock holds only** |
| any but ready/picked_up | cancelled | `cancel` | Reason required; stock returned to its lot |

Anything not in this table is refused by the service layer with a message naming
both states.

---

# 9 · Traceability

Each use case to the modules that realize it. The right-hand column is why this
document is worth writing: it shows that no use case is satisfied by a single
module, which is the argument for writing interface contracts between them.

| Use case | Modules involved |
|---|---|
| UC-1 Availability and price | `api/routes/public` · `services/geo` · `services/inventory` · `services/reference_data` |
| UC-2 Fill a prescription | `services/fills` · `services/inventory` · `services/allergy` · `ai/clinical` · `api/routes/fills` |
| UC-3 Replenish stock | `services/purchasing` · `ai/forecasting` · `services/inventory` · `services/fills` |
| UC-4 Respond to a recall | `ai/recall` · `services/ndc` · `services/alerts` · `services/inventory` |
| UC-5 Ask about live data | `ai/assistant` · `ai/queries` · `core/security` · audit logging |

**The observation that carried into the design document.** Four of the five cross
four or more modules. Every expensive defect found during implementation sat at one
of those seams — not inside a module, but in the contract between two. Document IV
§10 states those contracts explicitly, and it exists because of this table.

---

**Author and sole contributor:** Darryl Carpenter. No outside consultants.
**Source:** https://github.com/daintegriit/RxOnHand
