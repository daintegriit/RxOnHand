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

## 3. Recall matching — **done**
See `ai/recall.py` and `services/ndc.py`. The hard part was as expected: lot
codes live in a free-text field with no format. The resolution is that matching
reports its own confidence — an exact NDC + lot match quarantines stock, an
unreadable notice raises an alert asking a pharmacist to read it, and the two
are never collapsed.

Still open:
- Poll it on a schedule rather than only via the nightly run.
- `reviewed_at` on Recall is written by nothing yet; there is no UI to clear a
  manual-review flag once a pharmacist has looked.

## 4. Clinical checks — **three of four done**

Allergy matching, adherence and duplicate therapy are implemented in
`ai/clinical.py` and `services/allergy.py`. They run off the pharmacologic
classes openFDA publishes on NDC records, which is what made allergy matching
real data rather than a hand-maintained list of drug names.

Interaction severity remains out, and should stay out until there is a
maintained clinical source behind it. Every result the module returns states
that interactions were not checked, because a pharmacist who believes the
system checks them may stop checking them.

Still open:
- The allergy term map in `services/allergy.py` covers common terms. RxNorm
  ingredient codes would replace it and widen coverage considerably.
- `Customer.allergies` is free text. Structuring it would remove most of the
  "could not interpret" cases, which are currently the main limit.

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
