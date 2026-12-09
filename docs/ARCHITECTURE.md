# Architecture

## Layers

```
              ┌──────────────────────────┐
  customer →  │  /api/public/*           │  no auth, no counts, no PHI
              ├──────────────────────────┤
  staff    →  │  /api/{stock,drugs,...}  │  bearer token, scoped to one store
              ├──────────────────────────┤
              │  services/               │  inventory ledger, geo, alerts
              ├──────────────────────────┤
              │  ai/  (module registry)  │  each module: run(session, **kwargs)
              ├──────────────────────────┤
              │  models.py  →  database  │
              └──────────────────────────┘
```

Routes never contain business logic. `api/routes/intelligence.py` is generic over the
registry: a new module is a new class in `ai/`, not an edit to the router.

## The module contract

```python
class AIModule(ABC):
    key: str
    name: str
    status: ModuleStatus       # implemented | partial | planned
    requires: list[str]        # data prerequisites, surfaced at /api/ai/modules

    def run(self, session, **kwargs) -> ModuleResult:
        ...
```

Every result carries `confidence` and `notes`. A planned module raises
`NotImplementedYet`, which the API turns into a 501 — never a plausible-looking
fabricated answer.

## Why the fill workflow is a state machine

A status column with free transitions would let a fill jump from queued to picked-up,
which is exactly the mistake worth making impossible. `TRANSITIONS` in
`services/fills.py` is the whole rule set; every move goes through `_transition`, and an
illegal one raises `FillError`, which the API returns as 409 — the user did something out
of order, not a server fault.

Stock and the workflow meet in one place: `pull_stock` is the only function that both
advances state and calls `inventory.dispense`. Cancellation is its inverse
(`inventory.return_to_stock`), and it returns units to the originating lot so expiry
projections stay true.

## Why the ledger is the source of truth

`Batch.quantity_on_hand` is a mutable cache. `InventoryTxn` is append-only. Any
discrepancy between the two is a bug, and `test_ledger_balances_against_on_hand`
is where it surfaces. When a reconciliation job eventually exists, it rebuilds the
cache from the ledger, not the other way round.

## Forecasting method

| Piece | Choice | Why |
|---|---|---|
| Level & trend | Holt's linear, damped (φ=0.95), grid-searched α/β | Deterministic and reproducible; no optimizer seed to explain in a write-up |
| Weekly shape | Multiplicative day-of-week index over 8 weeks, clipped to [0.2, 2.5] | Pharmacy volume is strongly weekday-shaped; clipping stops a closed Sunday zeroing a forecast |
| Uncertainty | Residual σ against the *seasonal* fit | Measuring residuals against the level fit inflates σ by the weekly swing and oversizes safety stock |
| Reorder point | `lead-time demand + z(service level)·σ·√LT` | Standard newsvendor sizing; z from `statistics.NormalDist`, no scipy dependency |
| Validation | Rolling-origin, 4 folds × 7 days, vs seasonal-naive | A forecast without a baseline comparison is a number, not a result |

On the synthetic seasonal series used in the tests, the model's mean absolute error is
about a third lower than seasonal-naive. On real data it may not be — the API reports
`beats_baseline: false` when that happens and the UI says so next to the number.

## Where to be careful

- `bounding_box` degenerates near the poles. Fine for a retail chain; swap for PostGIS
  if it ever needs to be exact.
- The anomaly screen assumes roughly stable weekly volume. A newly stocked or seasonal
  item will trip it legitimately.
- `DispenseEvent.voided_at` must stay filtered out of `daily_demand`. Forgetting it
  anywhere new silently teaches the forecaster that cancelled fills were demand.
- Early-refill detection is deliberately *not* store-scoped: filling the same script at
  three branches in one week is exactly what a single-store view misses.
