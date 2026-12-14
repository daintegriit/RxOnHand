<div class="cover">
<div class="cover-kicker">Document IV</div>
<div class="cover-title">Design Specification</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Week 8, due 29 October 2026, major grade</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

## Contents

- 7. Architecture
- 8. Data model
- 9. Module specifications
- 10. Interface contracts
- 11. Error handling philosophy
- 12. Use case realization
- 13. Modification and management
- 14. Appendices

---

## 7. Architecture

### 7.1 Layers

The system is a four-layer stack. Each layer may call only the layer beneath it, and
the rule is enforced by import discipline rather than by convention: no module in
`services/` imports from `api/`, and no module in `models.py` imports anything from
the project at all.

![Figure 1](figures/fig-layers.png){width=3.92in .figimg}

[**Figure 1.** The four-layer architecture. Each layer may call only the one beneath it.]{.figcap}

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

The five intelligence modules, forecasting, expiry/anomaly risk, recall, transfers,
clinical, implement a common abstract contract rather than being endpoints of their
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

Every module returns the same envelope, `{module, generated_at, data, notes,
confidence}`, and registers itself into a module registry. The API exposes them
generically, so adding a sixth module means writing one class, not touching a router.

Two details are deliberate. A module whose prerequisites are unmet raises
`NotImplementedYet`, and **the API turns that into a 501 rather than into an empty
result**, the distinction between "nothing found" and "could not look" is preserved
all the way to the HTTP status code. And `status` is reported honestly to the client,
so a `PARTIAL` module announces itself as partial rather than presenting degraded
output as complete.

### 7.4 Deployment

![Figure 2](figures/fig-deploy.png){width=3.29in .figimg}

[**Figure 2.** Deployment. Four containers behind a TLS terminator.]{.figcap}

The `/api` proxy is same-origin deliberately: it removes cross-origin credential
handling from the browser entirely rather than configuring CORS around it.

---

## 8. Data model

### 8.1 Entities

Sixteen tables. The fields listed are those that carry design decisions, not the
full column list.

**`Store`**, a branch. `npi` and `source_name` are populated only for records that
came from the NPPES registry, and `from_the_registry()` is exactly the test
`bool(npi and source_name)`. Real data mode filters on it. `latitude`/`longitude`
may be null; an ungeocoded store is excluded from distance ranking rather than placed
at a default coordinate.

**`User`**, `role` is one of `pharmacist`, `technician`, `admin`; `store_id` is the
home branch.

**`Supplier`**, `lead_time_days` and `minimum_order_quantity`. Lead time is the
number that days-of-supply is measured against everywhere in the system.

**`Drug`**, `ndc`, name, strength, form, `controlled_schedule`, `pharm_classes`
(from openFDA), and the NADAC fields: `nadac_per_unit`, `nadac_pricing_unit`,
`nadac_effective`. The effective date is stored because a price without a date is an
assertion with no shelf life.

**`Batch`**, a lot: `lot_number`, `expiry_date`, `quantity_on_hand`, `store_id`,
`quarantined`. **`quantity_on_hand` is a cached projection of the ledger**, not the
source of truth.

**`InventoryTxn`**, the ledger. `reason` is one of `receipt`, `dispense`,
`adjustment`, `waste_expired`, `return`. Append-only.

**`Customer`**, **`Prescription`**, **`Fill`**, **`DispenseEvent`**, `Fill.status`
is the seven-state enum; `DispenseEvent` names the `Batch` it came from and carries a
`voided` flag.

**`PurchaseOrder`** / **`PurchaseOrderLine`**, `status` is `draft`, `submitted`,
`partial`, `received`, `cancelled`.

**`Alert`**, `kind`, `severity`, `dedupe_key`, `payload_json`, `acknowledged_at`.

**`Recall`**, **`AuditLog`**.


### 8.1.1 Class diagram

![Figure 3](figures/fig-class.png){width=6.2in .figimg}

[**Figure 3.** The core of the data model as a UML class diagram. Each class shows its name, then the attributes that carry design decisions, then its operations. `-` marks private and `+` public. The operation compartment is empty where the class has no operation of its own; only operations named in Section 9 are listed, rather than every accessor. Six of the sixteen tables are omitted for legibility: `User`, `Customer`, `Alert`, `Recall`, `AuditLog` and the join rows.]{.figcap}

### 8.2 The two invariants the model exists to protect

**Invariant 1; the ledger is the truth.**

```
Batch.quantity_on_hand == sum InventoryTxn.quantity_delta WHERE batch_id = Batch.id
```

The cached figure exists for query speed. It is reconstructible at any time, and the
test suite reconstructs it.

**Invariant 2, a dispense names its lot.**

Every `DispenseEvent` carries `batch_id`, not merely `drug_id`. Without it, a
cancellation could not return units to the lot they came from, and the expiry date of
returned stock would be lost; the units would become immortal, outliving the batch
they were part of.

### 8.3 Time

`models.today()` returns the current **UTC** date.

This exists because `date.today()` returns the machine's local date while every
timestamp in the system is UTC. West of UTC, during the evening hours, the local day
is already the previous day, so any query bounded by "the end of today" silently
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

### 9.1 `services/inventory.py`, the stock ledger

**Abstract.** Provides every operation that changes or reads physical stock: what is
on hand, which lots may be picked, receiving, dispensing, returning, and writing off
expired stock. Every stock figure anywhere in the system ultimately comes from here.

**Design.** Two ideas carry the module.

*The ledger is append-only.* No operation edits a past transaction. A correction is a
new transaction; a cancellation is a `return`; expiry is a `waste_expired`. The
history is therefore complete and auditable by construction rather than by policy.

*Picking is first-expiry-first-out.* `pickable_batches` returns lots ordered by
expiry date ascending, excluding quarantined lots and lots with zero quantity.
`dispense` walks that list taking what it can from each lot in turn. The alternative,
picking from whichever lot is largest, or most recent, causes short-dated stock to
accumulate behind long-dated stock and expire unnoticed.

**Exports**

| Function | Contract |
| ------------------------------------ | ------------------------------------ |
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


**Implementation notes.** For anyone writing against this module: never assign to `Batch.quantity_on_hand`
directly. Call `dispense`, `receive_stock` or `return_to_stock`, each of which
appends the ledger row in the same transaction as the update. A direct write
breaks the first invariant silently, because nothing in the system raises when the
cached column and the ledger disagree; the only symptom is a wrong number on a
screen. No instructions are needed for the system user, who never reaches this
module except through a fill or an order.

**Input and output.** Takes a store, a drug, a quantity, and on receipt a lot number and an expiry;
every call also carries a reason code that is written to the ledger. Returns the
lots picked with the quantity taken from each, or raises `InsufficientStock`.
Reads `Batch` and `InventoryTxn`; writes both. It opens no socket and touches no
file: the only output that leaves this module is rows.

**Subparts.** `InsufficientStock` (the only exception raised here) · `price_for` · `on_hand` ·
`on_hand_by_store` · `pickable_batches` (the FEFO ordering) · `receive_stock` ·
`dispense` · `return_to_stock` · `write_off_expired`.

**Error handling**

| Condition | Behaviour |
| -------------------------------- | ---------------------------------------- |
| `quantity <= 0` | `ValueError` |
| Expiry in the past on receipt | `ValueError` |
| Lot number empty on receipt | `ValueError` |
| Insufficient stock on dispense | **Not an error**, returns a shortfall |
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


**Concrete implementation.** `Batch` and `InventoryTxn` are the concrete representations, declared in
`models.py` and listed in Document X, Section 1. The module keeps no state between
calls: every quantity it reports is read from those two tables, which is what
allows the ledger to remain the authority. **FEFO** means first-expiry-first-out.
A batch is **pickable** when it is not quarantined, not expired, and has a positive
`quantity_on_hand`; nothing else qualifies.

### 9.2 `services/fills.py`, the fill workflow

**Abstract.** Owns the lifecycle of a prescription fill from acceptance to collection
or cancellation, and enforces who may perform each transition.

**Design.** The module is a state machine with a single `_transition` function
through which every status change passes. Transitions are legal or they are refused;
there is no path that sets a status directly.

![Figure 4](figures/fig-fill-states.png){width=6.5in .figimg}

[**Figure 4.** The fill state machine, as enforced by a single transition function.]{.figcap}

Three rules the machine exists to enforce, and the reasoning behind each:

**1. Stock commits when it is physically pulled.** Not at acceptance, not at
collection. If stock decremented at acceptance, the shelf and the system would
disagree for every prescription never collected, which is a large number.

**2. Whoever pulled it cannot silently verify it.** `verify` takes an explicit
`self_check` flag. A pharmacist who pulled the stock may still verify, because a lone
pharmacist on a Sunday shift is a real situation, but the action is recorded as a
self-check rather than passing as an ordinary verification.

**3. A short shelf part-fills rather than failing.** The customer gets what is there;
the balance is owed; the remainder queues as its own fill when stock lands.

**Exports**

| Function | Contract |
| -------------------------------- | ---------------------------------------- |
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
- *Pre:* fill is `awaiting_verification`; `user.role`  in  {pharmacist, admin}; if
  `user` pulled this fill then `self_check` is true.
- *Post:* status `ready`; verifier and timestamp recorded; `self_check` persisted.

`cancel`:
- *Pre:* status  not in  {`picked_up`, `cancelled`}.
- *Post:* every non-voided dispense event is returned to its originating lot with
  expiry preserved and then voided; the refill is handed back; status `cancelled`;
  reason stored; **no `InventoryTxn` row is deleted**.


**Implementation notes.** For another module's author: never assign to `Fill.status`. The legal transitions
are a mapping and `_transition` is private precisely so that a new caller cannot
invent a path through the workflow. Adding a status means adding it to that mapping
first; otherwise the operation refuses at run time rather than failing to compile.
For the system user: the buttons visible on a card in the fill queue are exactly the
transitions legal from its current state, which is why a card in Waiting offers no
way to verify.

**Input and output.** Takes a fill, the identity and role of the actor, and for a pull the quantity.
Returns the fill's new state, and writes dispense events and, where a balance is
owed, a new fill. Stock movement is delegated to `inventory.py`; this module never
writes a ledger row itself.

**Subparts.** `FillError` · `OPEN_STATUSES` · `_transition` (the only writer of `status`) ·
`fills_used` · `create_fill` · `pull_stock` · `verify` · `reject` · `hand_over` ·
`cancel` · `owed_balance_fill` · `queue_view`.

**Error handling**

| Condition | Behaviour |
| ------------------------------- | ----------------------------------------- |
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
8. **A cancelled fill is excluded from demand history**; the forecaster must not see it
9. Cancelling a picked-up fill is refused
10. A stock hold releases on receipt; a clinical hold does not

**Side effects.** Writes fills, dispense events and inventory transactions.

---


**Concrete implementation.** The legal transitions are a module-level mapping from a status to the set of
statuses reachable from it, and `_transition` is private, marked by the leading
underscore, so that no caller outside this file can move a fill. `OPEN_STATUSES` is
the set the queue view renders. A **self-check** is a verification performed by the
person who pulled the stock; an **owed balance** is units ordered minus units
pulled. Code in Document X, Section 4.

### 9.3 `services/purchasing.py`, ordering

**Abstract.** Turns forecast demand into suggestions, suggestions into orders, and
orders into stock on the shelf.

**Design.** Four stages, with a person between the second and third.

![Figure 5](figures/fig-purchasing.png){width=6.5in .figimg}

[**Figure 5.** The purchasing pipeline. A person stands between suggestion and draft.]{.figcap}

**A suggestion is not an order.** The forecaster proposes and a human commits, and
each suggestion carries the backtest confidence of the forecast that produced it, so
a low-confidence recommendation is visibly low-confidence at the moment money is
committed, which is the only moment that information matters.

**Receiving requires a lot number and an expiry per line.** This is the module's
hardest rule. Units without them cannot participate in FEFO picking, expiry
projection or a recall, which makes them worse than useless on the shelf: they occupy
space while being untrackable.

**Exports**

| Function | Contract |
| ------------------------------------ | ------------------------------------ |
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


**Implementation notes.** For another module's author: receiving is validated against what is still
outstanding on the line, so a delivery booked twice is refused on the second
attempt rather than doubling the stock. Do not work around that by adjusting the
batch directly; use `close_short` when a balance will never arrive. For the system
user: a refused receipt names which field is wrong, and nothing is written until
every line passes.

**Input and output.** Takes a store and supplier for a suggestion, lines of drug and quantity for an
order, and on delivery a quantity, lot number and expiry per line. Returns orders,
lines and receipt transactions, and releases fills that were waiting on stock.
Raises `PurchasingError` on anything it refuses.

**Subparts.** `PurchasingError` · `suggestions` · `create_order` · `submit` · `receive` ·
`release_held_fills` · `cancel` · `close_short` · `order_view`.

**Error handling**

| Condition | Behaviour |
| ---------------------------- | -------------------------------------------- |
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


**Concrete implementation.** `PurchaseOrder` and `PurchaseOrderLine` are declared in `models.py`. The reorder
arithmetic is a pure function of mean daily demand, lead time and safety stock, and
holds nothing between calls. **Lead-time demand** is mean daily demand multiplied
by the supplier's lead time; **safety stock** is a service-level factor times the
standard deviation of demand times the square root of lead time; a **short
shipment** is a delivery that closes a line below the quantity ordered. Code in
Document X, Section 5.

### 9.4 `ai/forecasting.py`, demand forecasting

**Abstract.** Produces a daily demand series for a drug, projects it forward, and
reports how well that projection has historically performed.

**Design.** Holt's linear method with a damped trend and a day-of-week seasonal
index.

*Why damping.* Undamped Holt extrapolates a trend indefinitely, which for pharmacy
demand produces absurd projections from short runs.

*Why day-of-week.* Pharmacy demand has a strong weekly shape, Monday is not
Saturday, and a model without it misreads that shape as trend.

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
on 25.3 against a threshold of 20, always one quiet day from failing, and never once
saying so.

**Known weakness, recorded rather than hidden.** 40 → 25.3 from a *single* genuine
zero-demand day is too much movement. The damping parameter is too aggressive. This
is documented, not fixed, and appears in the Final Project Evaluation.

**Exports:** `daily_demand`, `backtest`, and the registered `ForecastModule`.

**Imports.** `models`, `pandas`.

**Pre- and post-conditions.** *Pre:* the drug exists. *Post:* the series index is
contiguous daily dates with no gaps, days with no dispensing are zeros, not missing
entries, because a gap and a zero mean different things to a forecaster. Voided
events are excluded.


**Implementation notes.** For another module's author: treat this as a pure function. A forecast is computed
on each call and stored nowhere, so a caller needing many of them pays for each one;
there is no cache to warm. If a figure must persist, the caller is responsible for
persisting it. For the system user: a confidence of `low` on the ordering screen
means the backtest did not beat the baseline, and the suggested quantity should be
treated as a prompt to think rather than a number to accept.

**Input and output.** Takes a drug, a store, a history window and a horizon. Returns mean daily demand,
a projected daily series, and a pair of backtest errors, the model's and the
baseline's. Reads dispense history and writes nothing at all: no table in the
database records a forecast, which is why a forecast is recomputed rather than
looked up.

**Subparts.** `MIN_HISTORY_DAYS` · `INTERMITTENT_ZERO_SHARE` · `daily_demand` · `_dow_index` ·
`_holt` · `_fit` · `_project` · `backtest` · `DemandForecastModule`.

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


**Concrete implementation.** Demand is a list of one integer per day, and that list is the only data structure
this module owns. `_holt`, `_fit`, `_project` and `_dow_index` are private;
`MIN_HISTORY_DAYS` and `INTERMITTENT_ZERO_SHARE` are module constants that decide
when the model declines to fit at all. A **damped trend** is a slope multiplied by
a factor below one at each step, so the projection flattens instead of running away.
A **rolling-origin backtest** refits at successive cut points and measures each
forecast against what actually happened. The **seasonal-naive baseline** predicts
that this week repeats last week. Code in Document X, Section 6.

### 9.5 `ai/queries.py` and `ai/assistant.py`, the assistant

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
ran and how many rows it produced, never their contents. When such a query has run,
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
explanatory message while `/query`, direct invocation of the same whitelist,
continues to work. `meta()` reports the module as `IMPLEMENTED` or `PARTIAL`
according to whether a key is configured, so the client is told the truth about what
it is talking to.

**Exports:** `validate`, `execute`, `tool_schemas`, `available_queries`,
`AnthropicPlanner`, `ScriptedPlanner`.


**Implementation notes.** For another module's author: a new question is answered by adding a `Query` to the
whitelist with its parameter declarations, never by issuing SQL from a route.
Anything handed to the planner should be assumed to leave the building, so pass
query names and never rows. For the system user: the eight cards on the Ask screen
are the whole vocabulary; if a question cannot be expressed as one of them, the
system will say so rather than improvise.

**Input and output.** `queries.py` takes a query name and parameters and returns rows plus the query
that produced them. `assistant.py` takes a question in English and returns an
answer with the rows it used. The planner is the only part of the system that
sends anything to a third party, and what it sends is the question and the list of
query names, never a row.

**Subparts.** In `queries.py`: `QueryDenied` · `QueryInvalid` · `Param` · `Query` · the eight
query functions (`_stock_for_drug`, `_expiring_within`,
`_drugs_below_reorder_point`, `_supplier_lead_times`, `_stock_across_stores`,
`_queue_summary`, `_customer_fill_history`, `_customer_active_prescriptions`) ·
`tool_schemas` · `validate` · `QueryOutcome` · `execute`. In `assistant.py`:
`Planner` (a Protocol) · `AnthropicPlanner` · `PlannedQuery` ·
`InventoryAssistantModule` · `default_planner` · `available_queries`.

**Pre- and postconditions.** `validate` takes a planned step and accepts it only if the query is one of the
eight and every parameter matches its declared `Param`; otherwise it raises
`QueryDenied` or `QueryInvalid` and nothing runs. `execute` takes a validated step
and returns at most `MAX_ROWS` rows spanning at most `MAX_DAYS`, with any result
touching patient data marked `visible_to_model = False`. **Invariants:** no SQL
reaches the database that `validate` has not accepted, and no question consumes
more than `MAX_STEPS` steps.

**Error handling**

| Condition | Behaviour |
| --------------------------- | --------------------------------------------- |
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


**Concrete implementation.** `Query` and `Param` are frozen dataclasses, and the whitelist is a module-level
dictionary keyed by query name: adding a query means adding an entry, which is the
only way one can exist. The eight query functions are private; `validate` and
`execute` are the surface. `MAX_ROWS`, `MAX_DAYS` and `MAX_STEPS` are constants, not
arguments, so no caller can raise them. **visible\_to\_model** marks a result that
may be shown on screen but never returned to the planner. Code in Document X,
Section 7.

### 9.6 `ai/recall.py`, recall matching

**Abstract.** Matches held lots against the openFDA enforcement feed and quarantines
what matches.

**Design.** Three stages: fetch notices; normalise NDCs to the 9-character
labeler-plus-product key; parse lot codes from free-text notice bodies.

The third stage is where the design decision lives. Recall notices describe affected
lots in prose, and that prose is not machine-readable in general. The module
therefore produces **three** outcomes, not two:

| Outcome | Action |
| ---------------------- | -------------------------------------------------- |
| Lot code parsed and matches | **Quarantine** the batch; critical alert |
| Lot code parsed, no match | No action |
| Lot code **unparseable** | **Alert for a pharmacist to read it by hand**; no quarantine |

Guessing in either direction causes harm, over-quarantine destroys sellable stock,
under-quarantine leaves recalled product on the shelf, and a parser that cannot read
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


**Implementation notes.** For another module's author: supply a `RecallSource` rather than calling openFDA
directly, so the matcher stays testable and the feed can be swapped. For the system
user: a notice that recalls could not be checked is not the same as no recalls
found, and the screen is deliberately worded so the two cannot be confused.

**Input and output.** Takes a lookback window and a feed implementation. Returns recall records, the
batches it quarantined, and one alert per match. Reads the openFDA enforcement
endpoint over the network; raises `RecallFeedUnavailable` when it cannot.

**Subparts.** `RecallSource` (a Protocol) · `OpenFDARecallSource` · `StaticRecallSource` ·
`RecallFeedUnavailable` · `_ndcs_from` · `_severity_for` · `_upsert_recall` ·
`RecallMatchModule`.

**Pre- and postconditions.** The module takes a lookback window and a feed, and leaves recalls upserted by
identity, lots matched by NDC, and one alert per match. If the feed cannot be
reached it raises `RecallFeedUnavailable`. **Invariant:** absence of the feed is
never reported as absence of recalls.


**Concrete implementation.** `RecallSource` is a Protocol with two implementations, one reading openFDA and
one reading a fixed file, so the matcher can be tested without the network.
`_upsert_recall`, `_ndcs_from` and `_severity_for` are private. An **enforcement
report** is openFDA's record of a recall; **quarantine** is a flag on a batch that
removes it from picking without deleting it.

### 9.7 `services/allergy.py` and `ai/clinical.py`, clinical checks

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
term the module cannot interpret produces `unknown`, never `clear`, the absence of a
found conflict is not the presence of a performed check.

`set_aside` holds terms that are recognised but are not drug classes, latex, NKDA.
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


**Implementation notes.** For another module's author: the outcome of a check has three values, not two. A
caller that treats "could not be interpreted" as a pass removes the entire reason
this module exists. For the system user: drug-drug interactions are not checked at
all, and the screen says so on every fill rather than leaving the absence to be
inferred.

**Input and output.** Takes a customer and a drug. Returns a finding per check, each carrying one of
three outcomes rather than two: passed, hit, or could not be interpreted. Reads
customer records and fill history; writes nothing.

**Subparts.** In `allergy.py`: `NON_DRUG_ALLERGIES` · `AllergyFinding` · `AllergyCheck` ·
`split_allergies` · `drug_classes` · `check`. In `clinical.py`:
`ADHERENCE_THRESHOLD` · `ADHERENCE_WINDOW_DAYS` · `MIN_FILLS_FOR_ADHERENCE` ·
`DUPLICATE_CLASS_SUFFIX` · `_epc_classes` · `proportion_days_covered` ·
`ClinicalChecksModule`.

**Pre- and postconditions.** `check` returns, for each finding, a pass, a hit, or an explicit statement that
the check could not be interpreted. `proportion_days_covered` requires at least
`MIN_FILLS_FOR_ADHERENCE` fills inside `ADHERENCE_WINDOW_DAYS` and otherwise
returns "not computable" rather than a number. **Invariants:** an absent or
uninterpretable check is never displayed as a pass, and drug-drug interactions are
not checked at all.


**Concrete implementation.** `AllergyFinding` and `AllergyCheck` are dataclasses; `NON_DRUG_ALLERGIES` is a
frozen set used to discard entries that are not drugs; the adherence thresholds are
module constants rather than arguments. **PDC** is proportion of days covered, the
share of a window in which the patient held supply. **EPC** is established
pharmacologic class, the openFDA field used to detect duplicate therapy.

### 9.8 `services/reference_data.py`, federal data import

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
sometimes contains the business name, `"101 RX Pharmacy Inc, 9718 101ST Ave"`.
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


**Implementation notes.** For another module's author: inject a `Fetcher`. The parsing functions are pure
and are tested against saved responses, so no test needs the network, and none
should acquire the habit. For the system user: real data mode shows fewer fields
than demo mode because the public registries publish fewer fields, not because the
import failed.

**Input and output.** Takes HTTP responses from NPPES, the Census geocoder and the openFDA NDC
directory. Returns `PharmacySite` and `DrugProduct` records for the importer to
persist. Read-only with respect to the registries: nothing is ever sent back to
them.

**Subparts.** `Fetcher` (a Protocol) · `PharmacySite` · `DrugProduct` ·
`RETAIL_PHARMACY_TAXONOMIES` · `parse_pharmacy` · `parse_pharmacies` ·
`fetch_pharmacies` · `parse_coordinates` · `geocode` · `_clean_strength` ·
`_strip_business_name` and the name-tidying helpers.

**Pre- and postconditions.** Importing leaves only sites whose taxonomy is in `RETAIL_PHARMACY_TAXONOMIES`,
each keeping the registry source name it came from. A site that cannot be geocoded
is excluded from distance ranking rather than placed at a default coordinate.
**Invariant:** the federal registries are read and never written to.


**Concrete implementation.** `Fetcher` is a Protocol, which is what lets every test run without a network.
`PharmacySite` and `DrugProduct` are dataclasses that exist only to carry parsed
data to the importer. The name-tidying helpers and the suffix tables are private.
An **NPI** is a National Provider Identifier; a **taxonomy code** states what kind
of provider a site is, and only retail pharmacy codes are imported; **NADAC** is
the CMS weekly national average acquisition cost.

### 9.9 Supporting modules

**`services/geo.py`**, `haversine_miles` and `bounding_box`. The bounding box
pre-filters candidates in SQL before exact distance is computed in Python, which
keeps the public query inside its latency budget. An ungeocoded store is excluded
from ranking rather than placed at a default coordinate, because a store at (0, 0) is
in the Gulf of Guinea and would rank first for nobody.

**`services/ndc.py`**, NDC and lot-code normalisation. `normalize_ndc` reduces any
published form to the 9-character labeler-plus-product key; `extract_lot_codes` and
`mentions_all_lots` parse recall prose.

**`services/alerts.py`**, `upsert_alert` with de-duplication on `dedupe_key` among
unacknowledged alerts, so a nightly job does not spam the queue.

**`services/ratelimit.py`**, Redis fixed-window limiting; `client_identity` derives
the caller from `X-Forwarded-For` with the proxy chain accounted for.

**`api/routes/public.py`**, the public surface. `DATA_MODES`, `resolve_mode`,
`from_the_registry`, `store_identity`, `acquisition_price`,
`availability_bucket`. Three invariants are stated at the top of the file and
enforced through it: bands not counts; no controlled-substance locations; no path to
the customer table.

---


**Implementation notes.** For another module's author: never compare a password outside
`verify_password_or_waste_time`. A direct comparison reintroduces exactly the
timing difference the function exists to remove, and no test will catch it. Always
pass the `typ` you expect to `decode_token`; omitting it is what allows a refresh
token to be used as an access token. For the system user: a failed sign-in says
only that the combination was wrong, and does not reveal whether the account
exists.

**Input and output.** Takes a password, or a token and the token type the caller expects. Returns a
hash, a signed token, or a decoded payload; raises `TokenError` rather than
returning a falsy value, so a failure cannot be mistaken for an empty result.

**Subparts.** In `core/security.py`: `MAX_PASSWORD_BYTES` · `TokenError` · `hash_password` ·
`_dummy_hash` · `verify_password_or_waste_time` · `verify_password` · `_encode` ·
`create_access_token` · `create_refresh_token` · `decode_token` ·
`decode_access_token`.

**Pre- and postconditions.** `verify_password_or_waste_time` takes a candidate password and a user that may
not exist, and performs the same work either way, so the response time does not
disclose whether the account is real. `decode_token` takes a token and the `typ`
it expects, and returns the payload or raises `TokenError`. **Invariant:** the
token type is checked on every decode, so a refresh token is never accepted where
an access token is required.


**Concrete implementation.** This module holds no state and no data abstraction; it is routines, and the
routines are printed in Document X, Section 2. `_dummy_hash` and `_encode` are
private. `MAX_PASSWORD_BYTES` is 72, the limit bcrypt itself imposes, checked here
so that a longer password is refused rather than silently truncated. An **access
token** authorises a request and is short-lived; a **refresh token** obtains a new
access token and is not accepted in its place, which the `typ` claim enforces.

## 10. Interface contracts

The Final Project Evaluation records that **every expensive defect in this project
sat at a module boundary**. The contracts below are the specification of those
boundaries, written in the form that would have prevented them.

| Boundary | Contract |
| ----------------------- | ------------------------------------------------- |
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
| ------------- | ----------------------------- | ------------------------------ |
| **Found nothing** | The check ran; there is nothing to report | "0 recall notices matched your lots" |
| **Could not check** | The check did not run | "Recalls were not checked: feed timed out" |
| **Failed** | Something is broken | HTTP 500 |

Collapsing the second into the first is the specific failure this system is built to
avoid, because it is invisible: the screen looks identical, and the reader concludes
something false with no indication that they have.

### 11.2 Where each appears

| Module | "Could not check" is expressed as |
| ----------------- | ------------------------------------------------------- |
| Recall | `checked=None` plus an error string |
| Allergy | `state == "unknown"`, with `unevaluated` listing the terms |
| Adherence | `None`, never `0.0` |
| Forecasting | Confidence from backtest, surfaced on every suggestion |
| Geocoding | Store excluded from ranking |
| AI module registry | `NotImplementedYet` → HTTP 501, never an empty 200 |
| Assistant | Explicit refusal naming capabilities |

### 11.3 Error handling by layer

**Data layer:** constraints and migrations. Failures are exceptions.

**Service layer:** domain errors as typed exceptions, `ValueError` for invalid
input, `PermissionError` for role violations, `QueryDenied`/`QueryUnknown`/
`QueryInvalid` for the assistant. Business-normal outcomes, a shortfall, an
uninterpretable allergy, an unreadable feed, are **return values, not exceptions**.
This distinction is deliberate: an exception means something is wrong, and a short
shelf is not wrong.

**API layer:** maps domain exceptions to status codes. `ValueError` → 400;
`PermissionError` → 403; `NotImplementedYet` → 501; missing planner → 503; rate limit
→ 429. Detail is structured, not stringified.

**Interface:** displays the structured detail. An unknown is rendered as an unknown,
with a visual treatment distinct from both a success and a failure.

---

## 12. Use case realization

### 12.1 Primary use case, fill a prescription

**Actors:** technician, pharmacist · **Precondition:** a prescription is queued

| # | Actor | System |
| --- | ------------------------ | --------------------------------------------- |
| 1 | Technician opens the queue | Five lanes, branch-scoped |
| 2 | Selects a waiting fill | Customer, drug, quantity, allergy flag |
| 3 | Presses **Pull stock** | FEFO pick; `dispense` rows; → awaiting verification |
| 4 | — | *If short:* partial fill, owed balance recorded |
| 5 | Pharmacist presses **Run checks** | Allergy state, adherence, duplicates, and the interaction disclaimer |
| 6 | Presses **Verify** | Role checked; self-check detected and labelled; → ready |
| 7 | Customer arrives; **Hand over** | → picked up |
| 8 | *If short:* **Queue the N owed** | New queued fill for the balance |

**Alternate, allergy conflict.** At 5 the state is `conflict`; the pharmacist
presses **Send back** with a reason; the fill returns and the reason is stored.

**Alternate, uninterpretable allergy.** At 5 the state is `unknown`. This is the
case the design exists for: the pharmacist is told the system could not interpret the
term, rather than being told the patient is clear.

**Alternate, cancellation.** Units return to their originating lots with expiry
intact, events are voided, the refill is handed back, and the fill is excluded from
demand history.

### 12.2 Activity diagram, receiving a shipment

![Figure 6](figures/fig-receiving.png){width=4.07in .figimg}

[**Figure 6.** Receiving a shipment. Lot number and expiry are required on every line.]{.figcap}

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

### Appendix A, HTTP endpoints

Fifty endpoints across eleven routers.

| Router | Scope |
| ------------------ | ------------------------------------------------------ |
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

### Appendix B, Source layout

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

### Appendix C, Measurements

| | |
| --------------------------------- | --------------------------------------- |
| Backend application code | 7,962 lines |
| Test code | 3,391 lines, 17 files |
| Frontend | 3,085 lines TS/TSX, 1,538 CSS |
| HTTP endpoints | 50 |
| Database tables | 16 |
| Migrations | 5 |
| Test functions / cases | 216 / 262, all passing |
| Commits | 42 |

### Appendix D, Glossary

**Backtest**, Evaluating a forecast against held-out history to measure its error
before relying on it.

**Damped trend**, A trend term that decays over the projection horizon, preventing
indefinite extrapolation.

**Days of supply**, How long current stock lasts at forecast demand.

**Dedupe key**, The identity of an alert condition; re-running checks updates the
existing alert rather than stacking copies.

**FEFO**, First-expiry-first-out picking.

**Lead time**, Days between submitting an order and stock arriving.

**Lot / batch**; A manufacturing run with its own number and expiry date.

**NADAC**, National Average Drug Acquisition Cost, published weekly by CMS.

**NDC**, National Drug Code.

**NPPES**, The federal registry of healthcare providers.

**PDC**, Proportion of days covered; an adherence measure.

**PHI**, Protected health information.

**Quarantine**, A lot held back from picking pending recall review.

**Reorder point**, The level at which an order should be placed, from projected
demand over lead time plus safety stock.

**Seasonal-naive baseline**, Predicting this day's demand as the same weekday last
week. The benchmark the forecaster must beat to be worth using.

**Voided**, A dispense event cancelled but retained in the audit trail and excluded
from demand history.

---

**Author, editor and sole contributor:** Darryl Carpenter. No outside consultants.
**Source code:** https://github.com/daintegriit/RxOnHand
