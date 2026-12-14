<div class="cover">
<div class="cover-kicker">Document V</div>
<div class="cover-title">Test and Evaluation Plan</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Weeks 10 and 11, due 12 and 19 November 2026</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

> **Note on the form of this document.** It is both the test plan and the
> transcript of its execution, as the final submission requires. Where a section
> describes what was planned, it says so; where it reports what happened, it
> reports it, including where the two differ. Section 5 records the
> deviations without rewriting the plan to match the outcome.

## Contents

- 1. Objectives and success criteria
- 2. Integration plan summary
- 3. Module-to-technique mapping
- 4. Monitoring, reporting and correction
- 5. Schedule and deviations
- 6. Defence of the integration plan
- 7. Test entries
- 8. Testing techniques in detail
- 9. Monitoring and defect procedures in detail
- 10. Responsibility assignment
- 11. Execution transcript

---

---

# Part A, Introduction

## 1. Objectives and success criteria

### 1.1 Overall objective

To establish, by evidence rather than by assertion, that RxOnHand behaves as its
specification says it does, and in particular that **it never reports a check it
could not perform as a check that passed.**

That second clause is the project's governing rule, and it is the reason this test
plan is shaped as it is. A conventional suite answers "does the feature work?" This
suite must also answer "does the system correctly report the cases where it does not
know?" Those are different questions, and the second one is easy to pass by accident
while failing in production, because a wrong answer and a confident wrong answer look
identical on screen.

### 1.2 Success criteria

The system is considered acceptable when all five hold:

| # | Criterion | Measure |
| --- | ---------------------------------- | ---------------------------------- |
| **S1** | Every module has unit tests covering its stated pre- and post-conditions | Each module in the design document has a corresponding test file |
| **S2** | The ledger invariant holds after arbitrary operation sequences | `Batch.quantity_on_hand == Σ InventoryTxn.quantity_delta` asserted directly |
| **S3** | Every role restriction is enforced in the service layer, proven by a test that bypasses the interface | A denial test exists for each restricted operation |
| **S4** | Every "could not check" path is tested separately from its "checked and found nothing" counterpart | Paired tests exist for recall, allergy, adherence and geocoding |
| **S5** | The whole suite passes before every commit | Green at submission; see §11 |

**All five are met at submission.** S4 is the one that most deserves inspection,
and §7 entries T13, T14, T15 and T21 are where it is demonstrated.

### 1.3 Criteria per stage

| Stage | Objective | Success criterion |
| -------- | -------------------------------- | -------------------------------- |
| **Unit** | Each module correct in isolation | All unit tests pass; pre- and post-conditions from the design document are asserted |
| **Integration** | Module boundaries behave as contracted | Cross-module tests pass against a real database, not mocks |
| **Functional** | User-visible workflows complete end to end | Each use case in §12 of the design document is exercised |
| **Performance** | No operation is unusably slow at demonstration scale | Every screen renders in under a second with 12 branches and 330 days of history |
| **Acceptance** | The system demonstrates its specified behaviour to the client | The Week 14 demonstration, including audience-chosen inputs |

---

## 2. Integration plan summary

### 2.1 Order

Integration is **bottom-up**, in five tiers. A tier is integrated only once every tier
beneath it is passing.

![Figure 1](figures/fig-tiers.png){width=3.42in .figimg}

[**Figure 1.** Bottom-up integration in five tiers. A tier is integrated only once every tier beneath it passes.]{.figcap}

### 2.2 Test groups, order and ownership

| # | Group | Tier | Tests | Completed | Responsible |
| --- | ----------------------------------- | --- | ---- | ------- | ------------------- |
| T1 | Inventory ledger and FEFO | 1 | 9 | Dec 8 | D. Carpenter |
| T2 | UTC date handling | 1 | 3 | Dec 9 | D. Carpenter |
| T3 | NDC and lot normalisation | 1 | 13 | Dec 8 | D. Carpenter |
| T4 | Fill state machine and duties | 2 | 10 | Dec 8 | D. Carpenter |
| T5 | Partial fills, owed balances, refill limits | 2 | 7 | Dec 8 | D. Carpenter |
| T6 | Cancellation and demand exclusion | 2 | 5 | Dec 8 | D. Carpenter |
| T7 | Reorder suggestions | 2 | 3 | Dec 9 | D. Carpenter |
| T8 | Order lifecycle and receipt validation | 2 | 10 | Dec 9 | D. Carpenter |
| T9 | Hold-release discrimination | 2 | 2 | Dec 9 | D. Carpenter |
| T10 | Demand series construction | 2 | 4 | Dec 9 | D. Carpenter |
| T11 | Backtest against seasonal-naive baseline | 2 | 3 | Dec 9 | D. Carpenter |
| T12 | Allergy state resolution | 2 | 11 | Dec 9 | D. Carpenter |
| T13 | Adherence and duplicate therapy | 2 | 14 | Dec 9 | D. Carpenter |
| T14 | Recall matching and quarantine | 2 | 13 | Dec 8 | D. Carpenter |
| T15 | Alert de-duplication | 2 | 3 | Dec 8 | D. Carpenter |
| T16 | Federal reference data parsing | 2 | 32 | Dec 9 | D. Carpenter |
| T17 | NADAC catalogue discovery | 2 | 9 | Dec 9 | D. Carpenter |
| T18 | Authentication and configuration | 3 | 18 | Dec 8 | D. Carpenter |
| T19 | Rate limiting and caller identity | 3 | 10 | Dec 8 | D. Carpenter |
| T20 | Public lookup restrictions | 3 | 14 | Dec 9 | D. Carpenter |
| T21 | Assistant whitelist and PHI containment | 5 | 23 | Dec 9 | D. Carpenter |
| — | **Functional (manual)** | 4 | — | Dec 10 | D. Carpenter |
| — | **Acceptance (demonstration)** | — | — | Dec 10 | D. Carpenter + audience |

**216 test functions, 262 cases** (parameterised entries expand), all passing.

---

## 3. Module-to-technique mapping

The four techniques the assignment requires, each mapped to at least one named
module.

| Technique | Primary module | Also applied to |
| --------------- | --------------------------------- | ------------------------ |
| **Walkthrough** | `services/fills.py`, the state machine, read line by line against the transition diagram | `api/routes/public.py`, `ai/queries.py` |
| **Extensive logic testing** | `services/allergy.py`, every path through the four-state resolution | `services/fills.py`, `services/inventory.py` |
| **Input/output testing** | `services/reference_data.py`, real federal payloads in, parsed entities out | `services/ndc.py`, `api/routes/public.py` |
| **Verification** | `services/inventory.py`, the ledger invariant asserted as a property after arbitrary operation sequences | `services/ratelimit.py` (memory bound) |

Each is described with its evidence in §8.

---

## 4. Monitoring, reporting and correction

### 4.1 Monitoring

`make test` runs the full suite. The rule in force throughout: **the suite is green
before every commit.** No commit was made against a failing suite.

### 4.2 Reporting

Defects are recorded in the commit log, one commit per defect, with a message
stating **what was wrong** rather than what was edited. The log is therefore readable
as a defect register:

```
Stop a local named today from shadowing the function
Fix the NPI lookup that only worked on an empty table
Stop the demand series at the last complete day
Strip commas before matching business tokens in a street line
Stop reporting two different things as "allergy not verified"
```

### 4.3 Correction

The standing procedure, applied to every defect in §11:

1. Reproduce as a failing test, where the layer admits a test
2. Diagnose to a specific line and a stated cause
3. Fix
4. Confirm the new test passes and the suite stays green
5. Commit, one defect per commit, stating the cause

Step 1 was skipped for one class of defect only: visual faults, for which no
automated test exists. Those were reproduced by loading the page. §8.5 addresses the
gap honestly.

### 4.4 Known weaknesses in this procedure

Three, recorded rather than concealed:

**No continuous integration.** The suite runs locally. There is no stored history of
runs and no record of when a given test first passed. Twenty minutes of GitHub
Actions configuration would have produced one automatically. This is an omission, not
a judgment call.

**No coverage measurement.** Coverage is argued from the module-to-test mapping in
§2.2 rather than measured by instrumentation.

**No independent walkthrough.** See §10.

---

## 5. Schedule and deviations

### 5.1 Planned versus actual

| Milestone | Planned | Actual |
| ------------------- | -------------------- | --------------------------------- |
| Initial test plan draft | Week 10 (Nov 12) | Consolidated into this document |
| Final test plan | Week 11 (Nov 19) | Consolidated into this document |
| Unit tests | Through implementation | Written alongside each module, as planned |
| Integration tests | After unit tests per tier | As planned, bottom-up |
| Functional testing | Week 13 | Dec 10 |
| Acceptance test | Week 14 (Dec 10) | Week 14 (Dec 10) |

### 5.2 The deviation, stated plainly

**The test plan document was produced at the end of the project rather than in weeks
10 and 11.** The *testing* was not, tests were written alongside the code they cover
throughout, in the same sitting as the feature, and the bottom-up integration order
was followed as described. But the document consolidating them came late.

The cause is recorded in the Final Project Evaluation: a single developer working
alongside a full course load, with implementation outrunning documentation.

**What this cost.** Writing the plan first forces you to enumerate the tests you
*should* write, including the ones you would not think of while writing the code.
Working the other way round means the suite reflects the implementation's own
assumptions. The clearest evidence of that cost is defect D2 in §11: a test that had
always been one quiet day from failing, passing the whole time, because it was
written from the same mental model as the code it covered.

**What it did not cost.** The integration order and the technique coverage were
planned in advance and followed. The order in §2.1 is not reconstructed after the
fact; it is the order in which the modules were actually built and tested, and the
reason is in §6.

---
---

# Part B, Discussion

## 6. Defence of the integration plan

### 6.1 Why bottom-up

The dependency structure of this system is a stack, not a web, and three properties
of it make bottom-up the right choice.

**Every upper tier is meaningless without the tier below it.** There is no useful
test of "reorder this drug" that does not involve real stock movements, because a
reorder point is computed from demand history that is produced by dispensing. Stubbing
the inventory layer to test purchasing would mean stubbing the very behaviour that
makes the purchasing logic correct or incorrect.

**The foundation tier is the most reused.** `services/inventory.py` is called by
fills, purchasing, recall and the public lookup. A defect there appears as four
unrelated symptoms in four modules. Testing it first and thoroughly means that when
a fill test fails, the fault is in `fills.py`, because everything underneath is
already covered.

**The foundation tier has no dependencies of its own.** `inventory.py` imports only
`models`. It can therefore be tested completely with no test doubles at all, against
a real database. Every test in this suite runs against a real SQLite database with
real transactions; **not one module is mocked.** This is possible only because the
bottom of the stack is dependency-free, and it is why the integration tests test
integration rather than testing the fidelity of mocks.

### 6.2 Why not top-down

Top-down would require stubbing the inventory ledger, the single most consequential
component, for most of the project. The stub would encode my assumptions about FEFO
behaviour and partial dispensing, and the tests above it would verify agreement with
those assumptions rather than with reality. The defects this suite actually caught in
the fill workflow were all disagreements between what the caller expected of a
dispense and what a dispense does; a stub would have hidden every one of them.

### 6.3 Why not big-bang

Rejected on the assignment's own terms and on the evidence of §11. Four of the seven
recorded defects were at module boundaries. Big-bang integration surfaces all
boundary defects simultaneously, at the end, with no information about which boundary
is at fault.

### 6.4 The cost of this choice, admitted

The interface sits at tier 4 and was therefore integrated late, on the final working
day. Several visual defects that had existed for some time surfaced at once (D5 in
§11). A top-down skeleton with stubbed data would have surfaced them a week earlier.

**This is the one change I would make.** The correct plan is bottom-up for logic,
with a thin top-down interface skeleton built early and kept alive throughout, so
that the visual layer is never integrated for the first time at the end. The
distinction matters: the argument for bottom-up is about *dependency*, and the
interface's dependency on the API is real, but its *visual* defects do not depend on
anything and could have been found at any point.

---

## 7. Test entries

Twenty entries. Each states its objective, its success criterion, the technique
applied, and representative cases. Case names are the actual test function names in
the suite, so each entry is traceable to code.

---

### T1, Inventory ledger and FEFO picking

**Module:** `services/inventory.py` · **Tier:** 1 · **Technique:** verification,
logic testing · **Cases:** 9

**Objective.** Establish that stock figures are derived from the ledger and never
asserted independently, and that picking is first-expiry-first-out across lots.

**Success criterion.** `Batch.quantity_on_hand` equals the sum of its transactions
after any sequence of operations; FEFO order holds; quarantined and expired lots are
never picked.

**Representative cases**

- `test_dispense_picks_the_lot_that_expires_first`
- `test_dispense_splits_across_lots_when_one_is_short`
- `test_quarantined_lots_are_excluded`
- `test_expired_lots_are_never_picked_or_counted`
- `test_ledger_balances_against_on_hand`, **the invariant test**
- `test_dispense_refuses_to_go_negative`
- `test_stock_does_not_leak_between_stores`
- `test_store_price_overrides_the_catalog_price`

**Why these.** The third and fourth are the ones that matter most clinically: a
recalled lot that remains pickable is a patient-safety defect, not an inventory
defect. The fifth is the project's one genuine invariant check.

---

### T2, UTC date handling

**Module:** `models.today()` · **Tier:** 1 · **Technique:** logic testing ·
**Cases:** 3

**Objective.** Establish that "today" means the UTC day everywhere, independent of
the host's timezone.

**Success criterion.** `today()` returns the UTC date under a forced local timezone
west of UTC during the hours when local and UTC dates differ.

**Representative cases**

- `test_today_is_the_utc_date_whatever_the_machine_thinks`
- `test_todays_date_and_the_written_timestamp_agree`
- `test_the_local_date_is_what_used_to_break_it`, the regression

**Why these.** This group exists because of defect D1 (§11). The tests force
timezones with `TZ` and `tzset()` rather than waiting for the evening to come round
again, so the regression is reproducible at any hour. A test that only fails after
7 p.m. is not a test.

---

### T3, NDC and lot-code normalisation

**Module:** `services/ndc.py` · **Tier:** 1 · **Technique:** input/output testing ·
**Cases:** 13

**Objective.** Establish that NDC codes in any published form reduce to the same key,
and that lot codes are extracted from recall prose without false positives.

**Success criterion.** Equivalent NDCs match; different products never match;
non-lot-code text is never extracted as a lot code.

**Representative cases**

- `test_ndc_normalizes_to_eleven_digit_labeler_product`
- `test_our_three_segment_ndc_matches_openfdas_two_segment_form`
- `test_padding_differences_do_not_break_a_match`
- `test_garbage_never_matches_anything`
- `test_expiry_dates_are_not_mistaken_for_lot_codes`
- `test_the_ndc_in_the_notice_is_not_mistaken_for_a_lot_code`
- `test_all_lots_phrasing_is_detected`

**Why these.** The negative cases carry the weight. A false positive here quarantines
sellable stock; a false negative leaves recalled product on the shelf. Testing only
that real lot codes are found would leave both failure modes untested.

---

### T4, Fill state machine and separation of duties

**Module:** `services/fills.py` · **Tier:** 2 · **Technique:** walkthrough, logic
testing · **Cases:** 10

**Objective.** Establish that only legal transitions are possible and that role
restrictions hold against direct service-layer calls.

**Success criterion.** The happy path completes; every illegal transition is refused;
a technician cannot verify; a puller cannot verify their own fill without asserting a
self-check.

**Representative cases**

- `test_full_path_queue_to_pickup`
- `test_queueing_a_fill_moves_no_stock`, commitment timing
- `test_a_technician_cannot_verify`
- `test_the_person_who_pulled_cannot_verify_their_own_fill`
- `test_stock_cannot_be_handed_over_before_verification`
- `test_a_picked_up_fill_is_terminal`

**Why these.** The restriction tests call the service layer directly, bypassing the
interface entirely. This is deliberate: the interface hiding a button is a
convenience, not a control, and a test that drives the interface proves only that the
button is hidden.

---

### T5, Partial fills, owed balances and refill limits

**Module:** `services/fills.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 7

**Objective.** Establish that a short shelf produces a partial fill rather than a
failure, that the balance is tracked, and that refill counts cannot be overdrawn.

**Success criterion.** A partial fill dispenses what exists and records the
shortfall; the owed balance becomes its own fill; a prescription with two refills
permits exactly three fills, including under concurrent queueing.

**Representative cases**

- `test_a_short_shelf_produces_a_partial_fill`
- `test_the_balance_owed_becomes_its_own_fill_and_costs_no_refill`
- `test_the_original_fill_does_not_burn_a_refill`
- `test_a_script_with_two_refills_allows_exactly_three_fills`
- `test_queueing_several_at_once_cannot_overdraw_the_script`
- `test_an_expired_prescription_is_refused`
- `test_no_stock_puts_the_fill_on_hold`

**Why these.** The refill accounting is the subtlest logic in the module: the owed
balance must not consume a refill, because the customer has not received a second
dispensing; they have received half of the first.

---

### T6, Cancellation, return-to-lot and demand exclusion

**Module:** `services/fills.py` · **Tier:** 2 · **Technique:** logic testing,
verification · **Cases:** 5

**Objective.** Establish that cancellation returns units to their originating lot
with the expiry intact, hands back the refill, and removes the fill from demand
history without erasing the audit record.

**Success criterion.** The originating batch is restored with its expiry unchanged;
no ledger row is deleted; the forecaster does not see the cancelled quantity.

**Representative cases**

- `test_cancelling_returns_units_to_the_lot_they_came_from`
- `test_cancelling_hands_a_charged_refill_back`
- `test_a_cancelled_fill_is_excluded_from_demand_history`

**Why these.** The third spans two modules and is the most important single test in
the suite. A cancelled fill was never demand; counting it biases every forecast, and
therefore every reorder suggestion, and therefore money. It is also the test that
exposed defect D1.

---

### T7, Reorder suggestions

**Module:** `services/purchasing.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 3

**Objective.** Establish that drugs below their reorder point are suggested, that
well-stocked drugs are not, and that supplier minimums are respected.

**Success criterion.** As stated; the suggested quantity is at least the supplier
minimum.

**Representative cases**

- `test_a_drug_below_its_reorder_point_is_suggested`
- `test_a_well_stocked_drug_is_not_suggested`
- `test_a_supplier_minimum_raises_the_quantity`

**Why these.** The first two are the pair that exposed defect D2, and §11 explains
why they were passing for the wrong reason.

---

### T8, Purchase order lifecycle and receipt validation

**Module:** `services/purchasing.py` · **Tier:** 2 · **Technique:** logic testing,
input/output testing · **Cases:** 10

**Objective.** Establish the order state machine and the receipt rules that protect
the shelf from untrackable stock.

**Success criterion.** A draft promises nothing; receiving requires a lot number and
a future expiry on every line; a short shipment leaves the order partial.

**Representative cases**

- `test_an_order_starts_as_a_draft_and_promises_nothing`
- `test_a_draft_cannot_receive_stock`
- `test_a_receipt_without_a_lot_number_is_refused`
- `test_an_already_expired_lot_is_refused`
- `test_over_receiving_is_refused`
- `test_a_short_shipment_leaves_the_order_partial`
- `test_a_line_from_another_supplier_is_refused`
- `test_a_partially_received_order_cannot_be_cancelled`

**Why these.** Receiving is the only point at which untracked stock could enter the
system. Every other module assumes lot and expiry are present; this entry is what
makes that assumption safe.

---

### T9, Hold-release discrimination

**Module:** `services/purchasing.py` → `services/fills.py` · **Tier:** 2 ·
**Technique:** logic testing · **Cases:** 2

**Objective.** Establish that receiving a shipment releases fills held for *stock*
reasons and does not release fills held for *clinical* reasons.

**Success criterion.** Exactly that.

**Representative cases**

- `test_receiving_releases_a_fill_that_was_waiting_on_stock`
- `test_a_clinical_hold_is_not_released_by_a_shipment`

**Why these.** Two tests, and they are among the most valuable in the suite. The
natural implementation is "release held fills for this drug", which is wrong in a way
no user would report as a bug: a fill held for a prescriber question would quietly
reappear on the bench as ready to proceed. The second test is the entire reason the
two hold reasons are distinguished in the data model.

---

### T10, Demand series construction

**Module:** `ai/forecasting.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 4

**Objective.** Establish that the demand series excludes the day in progress and
excludes voided events, and that quiet days are zeros rather than gaps.

**Success criterion.** The series ends at the last complete day even when today's
date is passed explicitly; an explicit historical end is respected.

**Representative cases**

- `test_the_series_stops_before_the_day_in_progress`
- `test_an_explicit_end_of_today_still_excludes_the_day_in_progress`
- `test_an_explicit_historical_end_is_respected`

**Why these.** The second encodes a deliberate and slightly unusual design decision:
the clamp **outranks** an explicit argument, because all five production callers pass
today's date and would otherwise silently include a partial day. A test that did not
pin this down would permit a future change to "respect the caller" and reintroduce
defect D2.

---

### T11, Forecast backtest against the seasonal-naive baseline

**Module:** `ai/forecasting.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 3

**Objective.** Establish that the forecaster beats a seasonal-naive baseline on
seasonal data, declines to score insufficient history, and reports near-zero variance
on flat demand.

**Success criterion.** As stated.

**Representative cases**

- `test_backtest_beats_the_naive_baseline_on_a_seasonal_series`
- `test_backtest_declines_to_score_short_history`
- `test_flat_demand_produces_near_zero_sigma`
- `test_projection_follows_the_weekly_shape`

**Why these.** The second is the governing rule applied to statistics. A model with
too little history to evaluate must report that it cannot be evaluated, not report a
confidence figure computed from nothing.

---

### T12, Allergy state resolution

**Module:** `services/allergy.py` · **Tier:** 2 · **Technique:** extensive logic
testing · **Cases:** 11

**Objective.** Establish that every path through the four-state resolution is
correct, and in particular that `clear` is unreachable without something having been
examined.

**Success criterion.** `conflict`, `clear`, `unknown` and `none_on_file` are each
produced by their own conditions and never confused.

**Representative cases**

- `test_a_stated_allergy_matches_the_drugs_pharmacologic_class`
- `test_allergy_matching_survives_how_people_actually_type`
- `test_an_uninterpretable_allergy_is_not_reported_as_clear`
- `test_a_drug_with_no_class_data_cannot_be_cleared`
- `test_non_drug_allergies_are_not_counted_as_unevaluated`
- `test_a_record_holding_only_a_non_drug_allergy_is_clear`
- `test_a_partly_interpretable_record_is_not_clear`
- `test_no_allergies_on_file_is_its_own_state`
- `test_an_explicit_denial_of_allergies_reads_as_clear`
- `test_a_patient_with_no_allergies_recorded_is_not_cleared`

**Why these.** This is the entry where the governing rule is tested most densely, and
the reason for extensive path coverage rather than sampling: the states differ by
single conditions, and the failure mode is silent. The last two cases are the sharp
pair, an explicit *no known drug allergies* reads as clear, while an empty record
does not, because one is information and the other is its absence.

This entry grew out of defect D3 (§11), where two genuinely different situations were
being reported with the same words.

---

### T13, Adherence and duplicate therapy

**Module:** `ai/clinical.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 14

**Objective.** Establish that adherence is computed correctly from refill history
and returns no verdict rather than a false one when the data does not support one.

**Success criterion.** Continuous supply scores as adherent; gaps lower the score;
early refills do not inflate it; missing days-supply yields no verdict.

**Representative cases**

- `test_continuous_supply_scores_as_adherent`
- `test_gaps_between_fills_lower_the_score`
- `test_overlapping_early_refills_do_not_inflate_the_score`
- `test_a_single_fill_gets_no_verdict`
- `test_missing_days_supply_yields_no_verdict_rather_than_zero`
- `test_the_queue_badge_and_the_clinical_panel_cannot_disagree`

**Why these.** The fifth is the governing rule again: zero is a claim about a
patient's behaviour, `None` is a statement about the data, and reporting the first
when you mean the second defames a patient to their pharmacist. The sixth is a
consistency test across two surfaces that compute from the same source, the class of
defect where two screens disagree and both look plausible.

---

### T14, Recall matching and quarantine

**Module:** `ai/recall.py` · **Tier:** 2 · **Technique:** logic testing,
input/output testing · **Cases:** 13

**Objective.** Establish that matched lots are quarantined, unmatched lots are left
alone, and **unreadable notices are escalated rather than guessed at**.

**Success criterion.** All three outcomes occur under their own conditions; a feed
error is never reported as zero recalls.

**Representative cases**

- `test_an_exact_lot_match_quarantines_that_lot_only`
- `test_quarantined_stock_stops_being_sellable`
- `test_all_lots_phrasing_quarantines_every_lot_of_that_product`
- `test_a_different_product_is_left_alone`
- `test_an_unreadable_notice_flags_for_review_without_pulling_stock`
- `test_a_notice_naming_lots_we_do_not_hold_pulls_nothing`
- `test_the_recall_is_recorded_even_when_nothing_matched`
- `test_an_empty_feed_is_not_an_error`
- `test_class_one_is_critical_and_class_two_is_not`
- `test_rechecking_the_same_recall_does_not_duplicate_anything`
- `test_customers_who_received_the_recalled_lot_are_listed`

**Why these.** The fifth is the governing rule's clearest single test: a notice the
parser cannot read must produce an alert for a human, not a quarantine and not
silence. The second confirms the quarantine actually reaches the picking logic,
a flag that nothing honours is decoration.

---

### T15, Alert de-duplication

**Module:** `services/alerts.py` · **Tier:** 2 · **Technique:** logic testing ·
**Cases:** 3

**Objective.** Establish that repeated checks update an existing open alert rather
than stacking copies.

**Success criterion.** Running the same check twice leaves one alert, updated.

**Representative cases**

- `test_the_same_finding_twice_updates_rather_than_duplicates`
- `test_upsert_alert_accepts_every_field_its_callers_pass`
- `test_expiry_module_writes_an_alert_end_to_end`

**Why these.** The second is an interface-contract test: it asserts that the alert
writer accepts exactly the field set its four callers supply, which is the kind of
boundary agreement that §11 shows this project got wrong elsewhere.

---

### T16, Federal reference data parsing

**Module:** `services/reference_data.py` · **Tier:** 2 · **Technique:**
input/output testing · **Cases:** 32

**Objective.** Establish that real federal payloads parse into correct entities and
that records which cannot be parsed cleanly are **rejected rather than half-built**.

**Success criterion.** Practice addresses are used over mailing addresses;
business names are stripped from street lines; uncleanable records are dropped;
coordinates are not transposed.

**Representative cases**

- `test_the_practice_address_is_used_not_the_mailing_address`
- `test_a_business_name_typed_into_the_street_line_is_removed`
- `test_a_unit_number_after_a_comma_is_not_mistaken_for_a_business_name`
- `test_a_street_line_that_cannot_be_cleaned_is_dropped_entirely`
- `test_unusable_records_are_rejected_rather_than_half_built`
- `test_census_x_and_y_are_longitude_and_latitude_in_that_order`
- `test_an_unmatched_address_yields_none`
- `test_a_brand_name_echoing_the_generic_is_not_a_brand`
- `test_an_unfinished_bulk_ingredient_is_not_a_dispensable_product`
- `test_a_pharmacy_in_another_state_is_rejected`
- `test_a_combination_product_is_not_accepted_as_the_single_ingredient`

**Why these.** The largest entry in the suite, because external data is where
assumptions go to die. The second and third are a matched pair from defect D4: the
first version stripped business names but also ate legitimate unit numbers, and the
fix needed both tests to be correct simultaneously. The sixth exists because
transposed coordinates place every pharmacy in the wrong hemisphere while looking
entirely plausible in the database.

---

### T17, NADAC catalogue discovery

**Module:** `import_nadac.py` · **Tier:** 2 · **Technique:** input/output testing ·
**Cases:** 9

**Objective.** Establish that the current NADAC file's URL is **discovered from the
CMS catalogue** rather than constructed, and that discovery failures are explicit.

**Success criterion.** The dataset is chosen by title; a missing year falls back to
the previous one; total failure raises an error naming every year tried.

**Representative cases**

- `test_the_dataset_is_chosen_by_title_not_by_position`
- `test_no_dataset_for_that_year_returns_none_rather_than_a_near_miss`
- `test_discovery_falls_back_to_last_year`
- `test_discovery_raises_with_a_usable_message_when_nothing_matches`
- `test_a_csv_is_recognised_by_extension_when_the_media_type_is_missing`

**Why these.** This entry exists entirely because of defect D6, where a
plausible-looking URL was constructed rather than looked up and returned 404 on first
run. The second case is the direct guard: a near miss must be reported as no match,
because a near miss silently importing the wrong year's prices is worse than an
error.

---

### T18, Authentication, token typing and production configuration

**Module:** `api/routes/auth.py`, `core/config.py` · **Tier:** 3 · **Technique:**
logic testing · **Cases:** 18

**Objective.** Establish that access and refresh tokens are not interchangeable, that
tampered or expired tokens are rejected, and that an unsafe production configuration
is refused at startup.

**Success criterion.** Each token type is accepted only in its own role; production
settings refuse the development signing key, a short key, a CORS wildcard and SQLite.

**Representative cases**

- `test_a_refresh_token_is_not_accepted_as_an_access_token`
- `test_an_access_token_is_not_accepted_as_a_refresh_token`
- `test_a_refresh_token_carries_no_role`
- `test_a_token_signed_with_another_key_is_rejected`
- `test_an_expired_token_is_rejected`
- `test_a_missing_account_still_costs_a_bcrypt_round`
- `test_an_over_length_password_is_refused_rather_than_truncated`
- `test_production_refuses_the_development_signing_key`
- `test_production_refuses_a_cors_wildcard`
- `test_production_refuses_sqlite`

**Why these.** The first two are a matched pair testing a confusion that is easy to
introduce and catastrophic: a long-lived refresh token accepted as an access token
defeats the point of short access-token lifetimes. The sixth prevents a timing oracle
that would reveal which email addresses exist. The configuration tests are a startup
guard: the class of mistake they prevent, shipping with the development key, is
made by tired people on deployment day.

---

### T19, Rate limiting and caller identity

**Module:** `services/ratelimit.py` · **Tier:** 3 · **Technique:** verification,
logic testing · **Cases:** 10

**Objective.** Establish that limits are enforced per caller, that the window rolls,
that memory is bounded under a flood, and that a forged `X-Forwarded-For` prefix
cannot shift a caller's identity.

**Success criterion.** As stated; memory stays bounded under both a flood of distinct
callers and a flood of active ones.

**Representative cases**

- `test_requests_are_allowed_up_to_the_limit_then_refused`
- `test_callers_have_separate_budgets`
- `test_the_window_rolls_forward`
- `test_memory_is_bounded_under_a_flood_of_distinct_callers`
- `test_eviction_still_bounds_memory_when_every_caller_is_active`
- `test_a_forged_prefix_cannot_shift_the_identity`
- `test_without_trusted_proxies_the_socket_address_wins`
- `test_a_missing_client_does_not_crash`

**Why these.** The memory-bound cases are property assertions rather than example
tests, which is why this entry is also listed under verification: the claim is about
all inputs, not a chosen one. A rate limiter that allocates per distinct caller is
itself a denial-of-service vector, and the second of the pair is the harder case,
bounding memory when eviction cannot help because every caller is live.

---

### T20, Public lookup restrictions

**Module:** `api/routes/public.py`, `services/geo.py` · **Tier:** 3 · **Technique:**
input/output testing · **Cases:** 14

**Objective.** Establish that the public surface honours its three invariants and
that real-data mode shows only registry-sourced records.

**Success criterion.** Availability never reveals a count; demonstration stores are
excluded from real mode; an unknown mode falls back safely; a drug with no published
price shows no price rather than zero.

**Representative cases**

- `test_availability_buckets_never_reveal_a_count`
- `test_real_mode_shows_the_operator_nppes_records`
- `test_real_mode_drops_the_seeded_opening_hours`
- `test_a_store_without_registry_provenance_is_not_real_data`
- `test_an_unrecognised_mode_falls_back_to_the_invented_chain`
- `test_a_drug_cms_does_not_price_shows_no_price_rather_than_zero`
- `test_the_acquisition_price_carries_its_unit_week_and_what_it_is_not`
- `test_distance_between_two_known_towns_is_sane`
- `test_bounding_box_contains_the_point_and_widens_with_radius`

**Why these.** The second through fourth are defect D5's regression set: real mode
was falling back to the invented chain name for stores lacking registry provenance,
which put a seeded branch and a seeded phone number at the top of a list labelled
*real data*. The sixth is the governing rule applied to money, an unpriced drug
showing $0.00 is a false claim about a price, not a missing one.

---

### T21, Assistant whitelist, role scoping and PHI containment

**Module:** `ai/queries.py`, `ai/assistant.py` · **Tier:** 5 · **Technique:**
extensive logic testing · **Cases:** 23

**Objective.** Establish that the assistant cannot exceed its whitelist, cannot
exceed its bounds, cannot be used by the wrong role to reach patient data, and
**never shows patient rows to the language model**.

**Success criterion.** Every whitelisted query executes; everything else is refused;
patient rows reach the caller and not the model; every patient read writes an audit
row.

**Representative cases**

- `test_every_whitelisted_query_is_a_read`
- `test_an_unknown_query_name_is_refused`
- `test_an_unknown_parameter_is_refused_not_ignored`
- `test_a_missing_required_parameter_is_refused`
- `test_the_row_limit_cannot_be_raised_by_the_caller`
- `test_a_date_window_beyond_the_maximum_is_clamped`
- `test_a_technician_naming_a_patient_query_is_refused`
- `test_a_refused_query_reads_nothing`
- `test_patient_rows_are_returned_to_the_caller_but_not_to_the_model`
- `test_a_mixed_question_summarizes_only_the_non_patient_half`
- `test_reading_a_patient_writes_an_audit_row`
- `test_a_stock_query_writes_no_audit_row`
- `test_the_planner_cannot_loop_forever`
- `test_a_planner_naming_a_forbidden_query_ends_the_turn`

**Why these.** This is a security boundary, so the entry is adversarial rather than
illustrative: every case asks what happens when the planner misbehaves, not what
happens when it behaves. `test_an_unknown_parameter_is_refused_not_ignored` is the
important distinction, silently ignoring an unexpected parameter is the permissive
failure that makes injection possible. `test_a_refused_query_reads_nothing` confirms
that denial happens before execution rather than being a filter on results. And
`test_a_stock_query_writes_no_audit_row` is the negative half of the audit pair:
an audit log that records everything records nothing useful.

---

## 8. Testing techniques in detail

### 8.1 Walkthrough

**Applied to:** `services/fills.py`, `api/routes/public.py`, `ai/queries.py`.

The method: read the module line by line against its written specification,
for `fills.py`, the transition diagram in §12 of the design document; for
`public.py`, the three invariants stated as prose at the top of the file; for
`queries.py`, the four-step execution order (validate, authorise, audit, execute).

**What it found.** The walkthrough of `queries.py` is what established that the audit
write must precede the read rather than follow it, so that a failure during the read
still leaves a record of the attempt. No test would have suggested that; it came from
reading the order of operations and asking what happens if the fourth step throws.

**The honest limitation.** A walkthrough is defined as a review by someone other than
the author. Working alone, I could not have one. What I did instead, reading the
code against a specification written earlier, which is at least a different artifact
from the code, is weaker, and the defect record in §11 shows where the weakness
told: four of seven defects sat at module boundaries, which is precisely what a
second reader catches. §10 addresses this directly.

### 8.2 Extensive logic testing

**Applied to:** `services/allergy.py` (T12), `ai/queries.py` (T21),
`services/fills.py` (T4–T6).

Path coverage rather than example coverage. `allergy.py` resolves to four states by
combinations of three conditions, are there conflicts, is anything uninterpreted,
was anything examined, and the eleven cases in T12 exercise every reachable
combination, including the two that differ only by whether an empty record counts as
having been checked.

This technique was chosen for these modules specifically because their failure mode
is **silent**. A wrong allergy verdict produces a screen that looks exactly like a
right one. Sampling the state space would leave combinations untested with no symptom
to reveal them.

### 8.3 Input/output testing

**Applied to:** `services/reference_data.py` (T16), `services/ndc.py` (T3),
`api/routes/public.py` (T20), `import_nadac.py` (T17).

Black-box: real payloads in, expected entities out, with no reference to internals.
Fixtures are real NPPES, openFDA and CMS response shapes, including the awkward ones,
a business name typed into a street line, a strength with a per-unit suffix, a
distribution entry missing its media type, a two-segment NDC where the code expects
three.

**Why these modules.** Every one of them sits on a boundary with something I do not
control. The internal logic is simple; the difficulty is entirely in what arrives,
and the only way to test that is to feed it what actually arrives.

### 8.4 Verification

**Applied to:** `services/inventory.py` (T1), `services/ratelimit.py` (T19).

Not formal verification, no proof assistant is involved, but property assertion,
which is the strongest claim this project supports.

The ledger invariant is stated as a property over all operation sequences:

```
for all  batches b:  b.quantity_on_hand = sum { t.quantity_delta : t  in  InventoryTxn, t.batch = b }
```

`test_ledger_balances_against_on_hand` asserts it directly after a sequence of
receipts, dispenses, returns and write-offs, rather than checking a particular
expected number. The distinction matters: an example test confirms one outcome, a
property test confirms a relationship that must hold whatever the inputs were.

The rate limiter's memory bound is asserted the same way; the claim is "bounded for
all caller floods", and both the distinct-caller and all-active cases assert the
bound rather than a count.

### 8.5 The technique that is missing

**No automated testing of the visual layer.** Every defect in D7 (§11), text the
same colour as its background, a label clipped by an overflow rule, a badge stretched
by a flex rule, an element positioned off-screen at wide viewports, a fill queue
shipped with no CSS at all for several of its classes, passed the build and passed
the entire suite.

They were found by loading the page and looking at it. That is a legitimate technique
and it is how every one of them was caught, but it is manual, unrepeatable and
unrecorded. Visual regression testing (screenshot comparison) is the standard answer
and is not present here.

I am listing this as a gap rather than claiming the manual process as a plan, because
a plan that cannot be re-run is not a plan.

---

## 9. Monitoring and defect procedures in detail

### 9.1 Monitoring

`make test` before every commit; the suite must be green. In an organisation this
would be enforced by a pre-commit hook and by CI refusing the merge. Here it was
enforced by discipline, which is weaker, and §4.4 says so.

### 9.2 Defect reporting

One commit per defect. The message states the cause in English, in the imperative,
describing what was wrong rather than which lines moved. The log is the defect
register; §11 is drawn from it directly.

### 9.3 Defect correction

Reproduce as a failing test → diagnose to a line and a cause → fix → confirm the suite
is green → commit with the cause stated.

The reproduction step is the one that pays. Defect D2 was not understood until the
demand series was printed and inspected; the test that now covers it asserts the
clamp rather than the symptom, so a future change that reintroduces the cause fails
immediately rather than becoming flaky.

### 9.4 Regression policy

Every defect in §11 that occurred in a testable layer has a test that fails against
the old code. The tests are named after the cause rather than the symptom,
`test_the_local_date_is_what_used_to_break_it`,
`test_an_explicit_end_of_today_still_excludes_the_day_in_progress`, so a reader
encountering them later can tell what they are protecting against.

---

## 10. Responsibility assignment

| Activity | Responsible |
| ----------------------------- | ------------------------------------------- |
| Test plan design | D. Carpenter |
| Unit tests, all modules | D. Carpenter |
| Integration tests, all tiers | D. Carpenter |
| Walkthroughs | D. Carpenter |
| Functional testing | D. Carpenter |
| Acceptance demonstration | D. Carpenter, with audience-chosen inputs |
| Defect triage and correction | D. Carpenter |
| Monitoring compliance | D. Carpenter |

**This is a single-column table, and that is the finding.**

The assignment specifies that each team member performs at least one set of tests and
that every section is reviewed by someone other than its author. Working alone, the
second requirement cannot be met, and its absence is visible in the defect record:
four of the seven defects in §11 sat at module boundaries, which is exactly the class
a second reader catches in seconds. The NPI unpacking defect (D-minor, §11) is the
clearest example, `for (npi,) in session.exec(select(Store.npi))` attempts to
destructure a string, and it survived only because it had never run against a
populated table. Thirty seconds of another person's attention would have ended it.

What substituted: the test suite as a second opinion that never tires, and the written
invariants as the standing argument against my own shortcuts. Both are real, and
neither is a reviewer.

The circumstances are recorded in the Final Project Evaluation rather than here,
where they would be an excuse rather than a finding.

---

## 11. Execution transcript

### 11.1 Final state

```
$ make test
...
262 passed
```

216 test functions, 262 cases, 17 files, all passing at submission.

| Group | Tests | Result |
| ---------------------------------------------------- | --------- | ----------- |
| T1 Inventory ledger and FEFO | 9 | Pass |
| T2 UTC date handling | 3 | Pass |
| T3 NDC and lot normalisation | 13 | Pass |
| T4–T6 Fill workflow | 22 | Pass |
| T7–T9 Purchasing | 15 | Pass |
| T10–T11 Forecasting | 7 | Pass |
| T12–T13 Clinical | 25 | Pass |
| T14 Recall | 13 | Pass |
| T15 Alerting | 3 | Pass |
| T16 Reference data | 32 | Pass |
| T17 NADAC discovery | 9 | Pass |
| T18 Authentication | 18 | Pass |
| T19 Rate limiting | 10 | Pass |
| T20 Public lookup | 14 | Pass |
| T21 Assistant | 23 | Pass |

### 11.2 Defect record

Seven defects worth recording, with what caught each and what now prevents it.

---

**D1, Local date used where UTC was meant**
*Caught by:* `test_a_cancelled_fill_is_excluded_from_demand_history`, failing at
23:25 Eastern.
*Cause:* `date.today()` returns the machine's local date; every timestamp in the
system is UTC. West of UTC during evening hours the local day is already the previous
day, so queries bounded by "the end of today" silently dropped rows.
*Fix:* `models.today()` returning the UTC date, applied at roughly twenty call sites.
*Prevented by:* T2, which forces timezones with `TZ` and `tzset()` rather than
waiting for the evening.
*Note:* this did not look like a real failure. It looked like flakiness, which is the
most dangerous possible appearance for a defect to have.

---

**D2, A test passing for the wrong reason**
*Caught by:* two purchasing tests returning zero suggestions.
*Cause:* the demand series ended `[10, 10, 10, 0, 0]`. The trailing zeros were the
day in progress plus a day lost to D1. Holt's method reads a trailing run of zeros as
a downward trend. Measured: a four-day projection of 40.0 units becomes 25.3 with one
trailing zero, 14.4 with two, 6.5 with three.
*Fix:* clamp the demand series to the last complete day.
*Prevented by:* T10, which pins the clamp including when today's date is passed
explicitly.
*Note:* **the test had been passing on 25.3 against a threshold of 20.** It was always
one quiet day from failing and never said so. The sensitivity itself, 40 → 25.3 from
a single genuine zero-demand day, is documented as a known weakness in §9.4 of the
design document and in the Final Project Evaluation. It is not fixed.

---

**D3, Two different findings reported with the same words**
*Caught by:* reading the allergy module against the specification.
*Cause:* "allergy not verified" was being used both for *checked and nothing found*
and for *could not interpret this record*. A clinical difference reported as the same
string.
*Fix:* four explicit states, with `clear` requiring that something was actually
examined.
*Prevented by:* T12, eleven cases across the full state space.

---

**D4, Business names in street addresses**
*Caught by:* visual inspection of imported NPPES records.
*Cause:* NPPES address line 1 sometimes contains the business name,
`"101 RX Pharmacy Inc, 9718 101ST Ave"`. Displaying it put a real pharmacy's name
above an invented price.
*Fix:* `_strip_business_name`, with uncleanable records dropped from the import.
*Second fix:* the first version stripped only `.` when normalising tokens, so
`"Apothecary,"` kept its comma and never matched. Found by a test, not by inspection.
*Prevented by:* T16, including the matched pair confirming that a unit number after a
comma is **not** mistaken for a business name.

---

**D5, Invented data under a real heading**
*Caught by:* looking at the running application.
*Cause:* `store_identity` fell back to the invented chain name for stores lacking
registry provenance, placing a seeded branch and a seeded phone number at the top of
a list labelled *Real data*.
*Fix:* real mode filters on `from_the_registry()` and reports the count of hidden
demonstration stores.
*Prevented by:* T20.

---

**D6, A fabricated URL**
*Caught by:* a 404 on the importer's first run.
*Cause:* the importer was written against a plausible-looking undated "latest" NADAC
URL. CMS publishes only dated files. The address was constructed by pattern rather
than looked up.
*Fix:* query the CMS metastore catalogue by dataset title and read the current file's
URL from the result.
*Prevented by:* T17, including the guard that a near miss returns no match rather
than a wrong year.
*Note:* recorded in full in the Final Project Evaluation. A URL you constructed is a
hypothesis, not an address, and the same is true of an API signature, a field name
or a CSV column header.

---

**D7, The visual layer, collectively**
*Caught by:* loading the page.
*Cause:* various. Dark text on a dark rail. A lead-time marker label clipped by
`overflow: hidden`. A gradient positioned off the edge of wide viewports. A badge
stretched across a card by a flex rule. The fill queue shipped with no CSS at all for
several referenced classes. And the project rename, performed by careful
search-and-replace, missing the wordmark in the page header, because it is split
across elements as `Rx<span>OnHand</span>`, so the old name was never a contiguous
string in the file, and the verification grep searched for the same absent string and
came back clean.
*Fix:* individually, by looking.
*Prevented by:* nothing. See §8.5.
*Note:* every one of these passed the build and the full suite. Compilation is not
observation.

---

**D-minor, The NPI lookup that only worked on an empty table**
*Cause:* `for (npi,) in session.exec(select(Store.npi))` attempted to destructure a
string into a one-tuple. It had never failed because it had never run against a
populated table.
*Fix:* one line.
*Note:* included because it is the clearest single argument for code review in this
entire document. A second reader catches it immediately; a test suite only catches it
once the table has data in it; and I caught it by accident.

### 11.3 Defect distribution

| Location | Count |
| ------------------------------------------------------------- | ----------- |
| Module boundary (interface contract) | 4 |
| Within a single module | 1 |
| Visual layer (untestable by this suite) | 1 group |
| External data assumption | 1 |

**The concentration at boundaries is the headline finding of this test plan.** Both
sides of each boundary were individually defensible; the contract between them was
never written down. §10 of the design document, the interface contracts table, was
written in response, and it is the direct product of this defect record.

### 11.4 Performance evaluation

Measured informally at demonstration scale: 12 branches, 17 drugs, 330 days of
dispensing history. Every screen renders in well under a second; the nightly check
batch across all branches completes in a few seconds.

**These are observations, not measurements.** No instrumented timing was performed,
no load testing was conducted, and no profiling data exists. The targets in §5 of the
design document are therefore design intentions met in casual use rather than
verified results, and this plan does not claim otherwise. The Final Project
Evaluation records the same gap.

### 11.5 Acceptance test

The Week 14 demonstration, December 10, 2026. Scripted in `docs/DEMO.md`, which
includes a table of six error conditions prepared for audience-chosen inputs, the
brief invites the audience to choose, and the system's behaviour on unexpected input
is the part of it most worth showing.

The acceptance criterion is the one at the top of this document: that the system
demonstrates its specified behaviour, **including its correct reporting of the cases
where it does not know.**

---

**Author, editor and sole contributor:** Darryl Carpenter. No outside consultants.
**Source code:** https://github.com/daintegriit/RxOnHand
