# Roadmap

Ordered by what unblocks the most, not by what's most interesting.

## 1. Before anyone else touches the database
- ~~Alembic migrations.~~ **Done** — `make migrate`; the app refuses to serve
  against a schema it doesn't match.
- ~~Real `JWT_SECRET` handling and refresh tokens.~~ **Done** — production
  startup rejects the dev key, a CORS wildcard and SQLite.
- ~~Move the public rate limiter out of process memory.~~ **Done** — Redis when
  configured, with correct caller identity behind proxies.
- Token revocation. A stolen refresh token is good for 14 days and there is
  currently no way to kill it. Needs a `jti` claim and a denylist.

## 2. Finish the operational loop
- ~~Prescription fill workflow (queue → verify → dispense → pickup), including partial
  fills.~~ **Done** — see `services/fills.py`.
- ~~Purchase orders: turn a reorder recommendation into an actual order, and close the
  loop when the shipment is received.~~ **Done** — see `services/purchasing.py`.
- Order economics: suggestions ignore pack sizes, price breaks, and the cost of a courier
  run versus a scheduled delivery. Real ordering optimises against those, and the transfer
  module needs the same cost model before its suggestions can be trusted over reordering.
- Cycle counting: a reconciliation job that rebuilds `quantity_on_hand` from the ledger
  and reports drift.
- Pickup notification, and a way for a customer to check whether their fill is ready.
  This needs an identity model for customers, which the public API deliberately avoids
  today — don't bolt it onto the anonymous endpoints.

## 3. Recall matching (module, planned)
- openFDA enforcement feed, polled daily.
- NDC + lot-string normalisation (lot formats are inconsistent; this is the hard part).
- On match: set `Batch.quarantined`, raise a critical alert, list affected customers.

## 4. Clinical checks (module, planned) — in this order
1. Allergy matching via RxNorm ingredient codes. Deterministic and checkable.
2. Adherence scoring from fill gaps. Arithmetic.
3. Duplicate-therapy detection within an ingredient class.
4. Interaction severity — **only** with a licensed source, and only showing evidence
   with a citation per finding. An unvetted interaction checker is worse than none,
   because staff will trust it.

## 5. Assistant (module, planned)
Build in this order and don't skip ahead:
1. `QUERY_TOOLS` executor over the existing whitelist.
2. Role scoping per tool (a technician's assistant can't read prescription notes).
3. Audit logging on every customer record touched.
4. Only then, the model layer that plans over the tools.

The model never sees the database. It emits an intent against the whitelist; the server
executes it. Anything else is a prompt-injection path into patient data.

## 6. If this becomes a paper
The honest research question here isn't "can an LLM run a pharmacy". It's narrower and
more defensible:

- **Forecasting**: does a seasonality-aware baseline beat standard practice (a fixed
  par level) on waste and stock-out rate? Both are measurable from the ledger. The
  backtest harness already exists.
- **Transfers**: how much waste does inter-store rebalancing avoid versus reordering,
  once courier cost is modelled? Needs the cost model that `transfers.py` currently
  flags as missing.

Both need real dispensing data, which is the actual bottleneck. Simulated results
belong in a methods section, not a results section.
