# RxOnHand

A real-time pharmaceutical inventory and customer information system for a small
pharmacy chain, with an intelligence layer on top of it.

Two audiences, two surfaces:

- **Staff console** — the fill queue, what's on the shelf at this counter, how long it
  lasts, what's about to expire, and what to reorder.
- **Customer lookup** — an unauthenticated page where someone can search a medication,
  see which nearby branch has it, what it costs, and how far away it is.

## The fill workflow

```
queued ──▶ in_progress ──▶ awaiting_verification ──▶ ready ──▶ picked_up
  │            │                    │                  │
  └────────────┴────────────────────┴──────────────────┴──▶ cancelled
  ▲            │                    │
  └── on_hold ─┴────────────────────┘
```

Three rules the state machine exists to enforce:

**Stock commits when it is physically pulled** — not when the fill is queued, not when
the customer arrives. Anything else means the shelf count and the shelf disagree.

**Whoever pulled it cannot verify it.** A technician can queue, pull and bag; only a
pharmacist signs off. A pharmacist verifying their own pull is refused unless the
self-check is recorded explicitly — a lone pharmacist on a Sunday shift is real, so it's
a recorded exception rather than a silent one.

**A short shelf part-fills rather than failing.** The customer gets what there is today,
the balance is owed, and the remainder queues as its own fill once stock lands.

Cancelling returns units to the lot they came from — the expiry date travels with them —
hands back any charged refill, and voids the dispense events rather than deleting them.
Voided events stay in the audit trail but are excluded from demand history: a cancelled
fill was never demand, and counting it would bias every forecast downstream.

## Closing the loop

```
forecast ──▶ suggestion ──▶ draft order ──▶ submitted ──▶ received
                                                             │
                          fills held for that drug release ◀──┘
```

A suggestion is not an order. The forecaster proposes and a human commits — auto-ordering
is reasonable later, but only after someone has watched these numbers for a season. Each
suggestion carries the backtest confidence that produced it, so a low-confidence
recommendation is visibly low-confidence at the moment money is committed.

Receiving requires a lot number and expiry per line. Units without them can't take part
in FEFO picking, expiry projection, or a recall, which makes them worse than useless on
the shelf.

Only fills held *for stock reasons* release when a shipment lands. A fill held because of
a question for the prescriber has nothing to do with the wholesaler, and reviving it would
put a clinical hold back on the bench without anyone deciding to.

## What actually works today

| Module | Status | What it does |
|---|---|---|
| Demand forecast & reorder plan | **Implemented** | Holt's linear method with a weekly shape, safety stock from observed variance, reorder point, and a rolling-origin backtest against a seasonal-naive baseline |
| Expiry & waste exposure | **Implemented** | Projects, lot by lot, how many units won't sell before expiry given FEFO picking, priced at lot cost |
| Dispensing anomaly screen | **Implemented** | Volume z-scores per drug and early-refill detection across branches |
| Inter-store transfers | **Implemented** | Pairs a short branch with a nearby one holding surplus, sized so neither ends up short |
| Purchase ordering | **Implemented** | Forecast-driven reorder suggestions, draft → submit → receive with lot and expiry capture, partial deliveries, and held fills released automatically when their stock lands |
| Fill workflow | **Implemented** | Queue → pull (FEFO, partial-fill aware) → pharmacist verify → pickup, with refill accounting and cancel-with-restock |
| Recall matching | **Implemented** | Matches the openFDA enforcement feed by NDC and lot code; quarantines confident matches, flags unreadable notices for a pharmacist rather than guessing |
| Natural-language assistant | **Implemented** | Plans over a whitelist of server-side reads; the model never sees the database and cannot raise a row limit, name a table or reach a query its caller's role was not shown. Patient queries need a pharmacist, are audited, and their rows are never sent to the model. Works with no model configured — the queries can be asked by name |
| Allergy, adherence, duplicate therapy | **Implemented** | Allergy matched against openFDA pharmacologic class; adherence by proportion of days covered; duplicate therapy within a class. Anything it cannot interpret is reported as unverified, never as clear |
| Drug-drug interactions | **Deliberately absent** | Needs a maintained clinical source. An interaction checker on an unvetted source is worse than none, because staff stop checking themselves |

`GET /api/ai/modules` returns this same table at runtime. Keep it honest — it's the
one place the system says what it can't do.

## Deploying

Running the whole stack in containers, which is the shape the deploy has —
nginx serving the built frontend with `/api` proxied on the same origin:

```bash
make up          # builds and starts, detached, prints the URL
make docker-seed # fills the container's Postgres — not backend/rxonhand.db
make logs
make down
```

The container stack has its own Postgres. Nothing imported against the local
SQLite file is in it, which is why `make docker-seed` exists and why it runs the
same three commands the server will run after a deploy.

`docs/DEPLOY.md` has the full path to a public URL. The short version:

```bash
cp .env.docker.example .env.docker   # fill in JWT_SECRET and POSTGRES_PASSWORD
docker compose --env-file .env.docker up --build
docker compose --env-file .env.docker exec api python -m app.seed
```

The frontend serves the API at `/api` on its own origin, so CORS and
cross-origin tokens don't exist in the deployed shape. The API migrates before
it serves and refuses to start against a schema it doesn't match.

## Running it locally

```bash
make setup      # venv + pip install + npm install + .env
make migrate    # build the schema from migrations
make seed       # 12 branches, 17 drugs, 330 days of simulated dispensing
make api        # http://localhost:8017  (docs at /docs)
make web        # http://localhost:3017
```

`make reset` rebuilds the demo database from scratch. It is not an upgrade
path — `make migrate` is. Deleting the database stopped being a routine step
when migrations landed.

Or in VS Code: **Run and Debug → API (uvicorn, reload)**, then `npm run dev` in
`frontend/`. Recommended extensions and a launch config are committed in `.vscode/`.

Seed logins (password `pharmacy123`):

| Account | Role | Home branch |
|---|---|---|
| `pharmacist@rxonhand.local` | pharmacist | Clifton |
| `tech@rxonhand.local` | technician | Clifton |
| `manager@rxonhand.local` | admin | Newark Ironbound |

Use the **Viewing** dropdown to switch branches. Montclair is deliberately short
on amlodipine and Cherry Hill is sitting on a levothyroxine lot that will expire
unsold, so the forecasting, transfer and expiry modules have something real to
find.

The customer lookup is at `/` and needs no account. It asks the browser for a
location to sort branches by distance.

## Shape of it

```
backend/app/
  models.py            domain: Store, Drug, Batch, InventoryTxn, Customer, Prescription, Alert
  services/inventory.py FEFO picking, receiving, write-offs — every quantity change lands here
  services/fills.py    the fill state machine and refill accounting
  services/purchasing.py reorder suggestions, orders, receiving, fill release
  services/geo.py      haversine + bounding box for the store finder
  ai/base.py           AIModule contract + registry; new modules register themselves
  ai/forecasting.py    module 1
  ai/risk.py           modules 2 and 3 (+ recall stub)
  ai/transfers.py      module 5
  ai/clinical.py       allergy, adherence, duplicate therapy
  ai/queries.py        the assistant's whitelist -- the security boundary, read this first
  ai/assistant.py      the planner over that whitelist
  api/routes/public.py the unauthenticated customer surface
  seed.py              the simulator
frontend/src/
  pages/FindPharmacy.tsx   customer lookup
  pages/Runway.tsx         staff dashboard
  pages/Queue.tsx          the counter's work board
  pages/Ordering.tsx       suggestions and open purchase orders
  pages/Ask.tsx            plain-language questions, and the queries behind them
```

Three decisions worth knowing before you change anything:

**Stock lives on lots, never on drugs.** A pharmacy dispenses from a specific lot with
a specific expiry. Expiry projection and recall handling are impossible without it.

**Every quantity change writes an `InventoryTxn`.** `Batch.quantity_on_hand` is a cached
projection of that ledger, and `test_ledger_balances_against_on_hand` holds them together.

**A prescription authorises one original fill plus N refills.** The original doesn't burn
a refill; neither does the balance owed from a partial. `Fill.consumes_refill` records
which kind a fill is at queue time, and refills are charged when stock is pulled.

**Stock is scoped to a store.** There is no chain-wide "on hand" in any operational
sense — a customer collects from one counter. `store_id` is required everywhere;
cross-store rollups are separate, explicit calls.

## What the public API deliberately won't tell you

`/api/public/*` is unauthenticated, so treat every field as published:

- **No exact counts.** Customers see in stock / limited / out. Exact quantities are
  competitive information and invite stockpiling during a shortage.
- **No controlled-substance availability by location, ever.** Publishing which branch
  holds CII stock is a robbery and diversion risk. Those return "call the pharmacy".
- **Nothing touches the customer table.** Someone checking a price is not a patient record.

The rate limiter in `public.py` is per-process and correct for one worker. Move it to
Redis or the edge before this faces the internet.

## The two data modes

The customer lookup has a switch, and it is not a theme — the two modes show different
facts.

**RxOnHand demo** (default) is an invented chain: invented stock, invented per-store
prices, seeded opening hours. It names no real business, so it can show the whole
product — availability by branch, cash price per unit, nearest branch holding it.

**Real data** is what public sources actually provide. Pharmacy names, addresses and
phone numbers come from the federal NPPES registry; the price is the CMS National
Average Drug Acquisition Cost. It shows no availability and no opening hours, because
no pharmacy publishes live stock and NPPES does not carry hours.

The gap between the two modes is the honest answer to "why not just use real
pharmacies": every feature RxOnHand mode has and real mode doesn't is one that needs
data no public source provides. GoodRx is the proof — it has real prices for tens of
thousands of pharmacies and shows no stock at all, because it can't get that either.

Two rules hold the split up, and `test_public_lookup.py` pins both:

- An unrecognised mode falls back to the demo chain. Defaulting the other way would let
  a typo in a query string promote invented stock onto a real pharmacy's name.
- NADAC is an **acquisition** cost — what pharmacies pay, not what they charge — and the
  pricing unit and effective week travel with the number so the label can say so. A bare
  figure beside a pharmacy's name reads as that pharmacy's price, which would be a new
  false claim wearing a citation.

## Honest limits

- `SQLModel.create_all` builds the schema. Bring in Alembic before anyone else has data.
- Forecasts assume demand holds. A prescriber leaving town or a formulary change breaks
  that, and the model will not know why.
- Waste projections don't net out returnable stock, so they overstate loss where the
  wholesaler takes returns.
- The simulator restocks at roughly 40 days of demand per lot, so lots clear long
  before they expire. A short shelf life alone never produces waste when order size
  tracks demand — the one dead-stock case in the seed is a bulk buy followed by a
  demand collapse, which is how it actually happens. Don't read "zero lots at risk"
  as evidence the expiry module works; read `test_expiry_module_writes_an_alert_end_to_end`.
- **This is not a HIPAA-compliant system.** It has audit logging and role separation as
  a starting point. Encryption at rest, BAAs, session policy, and breach procedures are
  all absent. Don't put real patient data in it.
- Transfer suggestions ignore courier cost, and controlled-substance transfers carry DEA
  recordkeeping this system does not generate.

## Tests

```bash
make test
```

`test_inventory.py` covers FEFO order, cross-store isolation, quarantine, and ledger
balance. `test_forecasting.py` asserts the model beats the naive baseline on a seasonal
series — if that fails, the model regressed; fix it rather than deleting the assertion.
`test_public_lookup.py` pins the customer-facing rules so a refactor can't quietly drop
them. `test_fills.py` is mostly about what the counter must *not* be able to do:
technicians verifying, self-checks slipping through unrecorded, handovers before
verification, scripts overdrawn by queueing several fills at once, and cancelled fills
leaking into demand history.
