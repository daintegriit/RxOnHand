<div class="cover">
<div class="cover-kicker">Document IX</div>
<div class="cover-title">Source Code Index<br>and Loading Instructions</div>
<div class="cover-rule"></div>
<div class="cover-meta">
<p><strong>Project</strong>: RxOnHand: An AI-Driven Pharmaceutical Real-Time Inventory and Customer Information System</p>
<p><strong>Team</strong>: RxOnHand</p>
<p><strong>Course</strong>: CMPT/CSIT 515, Software Engineering &amp; Reliability, Fall 2026</p>
<p><strong>Instructor</strong>: Dr. H. A. Johnson</p>
<p><strong>Institution</strong>: Montclair State University</p>
<p><strong>Milestone</strong>: Week 11 and Week 14</p>
<p><strong>Contributors to this document</strong>: Darryl Carpenter (author and editor)</p>
</div>
</div>

# 1 · Where the code is

**Where the code itself is.** The eight modules that carry the system's logic, 2,642 lines, are printed in full in Document X. Every other file listed below, the remaining routers, the migrations, the React front end and the 216 tests, is on the flash drive at the path given in this index. Nothing is on the drive that is not listed here, and nothing is listed here that is not on the drive.


The complete source accompanies this binder on the flash drive, and is also public at
**https://github.com/daintegriit/RxOnHand**, tagged `csit515-final` at the state
submitted.

The system is 16,787 lines across 93 files. Printing it would add roughly 300 pages
to this binder and would be unreadable in that form, so what follows is an index: the
layout, every file with its size and purpose, and instructions for loading and
running the system from the flash drive.

# 2 · Loading and running

The whole stack runs in containers. From the project folder:

```
make up
```

That brings up PostgreSQL, Redis, the API and the web server together, and prints the
address once all four report healthy:

```
RxOnHand is at http://localhost:8080
```

`make logs` follows the output. `make down` stops everything.

To run the halves separately during development:

| Command | Effect |
| -------------- | ---------------------------------------------------------- |
| `make setup` | Creates the virtualenv, installs Python and npm dependencies, writes `.env` |
| `make migrate` | Builds the database schema from the migration history |
| `make seed` | Loads 24 branches, 15 drugs and 330 days of simulated dispensing |
| `make api` | API on `http://localhost:8017`; generated documentation at `/docs` |
| `make web` | Web interface on `http://localhost:3017` |
| `make test` | Runs the full suite, 262 cases |

`make reset` rebuilds the demonstration database from nothing. It is **not** an
upgrade path; `make migrate` is.

**Accounts.** Three are seeded. The password for all three is `pharmacy123`.

| Account | Role |
| ------------------------------------------------- | ----------------------- |
| `pharmacist@rxonhand.local` | Pharmacist |
| `tech@rxonhand.local` | Technician |
| `manager@rxonhand.local` | Administrator |

Full operating instructions are in Document VI, the User Manual.

# 3 · Layout

```
backend/
  app/
    models.py            16 tables, 6 enums, the UTC date function
    api/routes/          11 routers, 50 HTTP endpoints
    services/            inventory, fills, purchasing, allergy, geo,
                         ndc, alerts, reference_data, ratelimit
    ai/                  base, forecasting, risk, recall, transfers,
                         clinical, queries, assistant
    core/                configuration, database session, security
    import_nadac.py      CMS acquisition cost importer
    import_reference.py  NPPES and openFDA importer
    seed.py              demonstration data generator
  migrations/versions/   5 Alembic migrations
  tests/                 17 files, 216 test functions, 262 cases
frontend/
  src/pages/             10 screens
  src/components/        chart, map, theme and data-mode controls
  src/api.ts             typed client
  src/theme.css          4 themes, 2 densities
docs/                    this binder and its companion documents
```

# 4 · What each part does

**`models.py`**, every persisted entity. The two load-bearing relationships are that
a dispense event names the *batch* it came from, not merely the drug, and that
`Batch.quantity_on_hand` is a cached projection of the append-only transaction ledger
rather than an independently edited number.

**`services/`**, every business rule. No router contains one. The practical test
applied throughout: if the frontend were deleted entirely, would every rule still
hold?

**`ai/`**, five intelligence modules implementing one abstract contract, registered
into a module registry and exposed generically, so adding a sixth means writing one
class rather than touching a router.

**`api/routes/`**, HTTP, serialisation, authentication and rate limiting. Business
rules live one layer down.

**`frontend/src/`**, two surfaces: the authenticated staff console and the public
customer lookup. No CSS framework, no component library and no charting library; the
forecast chart and the branch map are hand-drawn SVG.

# 5 · File manifest

### Backend root, 1,677 lines

| File | Lines |
| ---------------------------------------------------------- | --------------: |
| `demand.py` | 124 |
| `import_nadac.py` | 228 |
| `import_reference.py` | 277 |
| `main.py` | 80 |
| `models.py` | 384 |
| `schemas.py` | 184 |
| `seed.py` | 400 |

### Core, 304 lines

| File | Lines |
| ---------------------------------------------------- | --------------------: |
| `config.py` | 117 |
| `db.py` | 83 |
| `security.py` | 104 |

### API plumbing, 64 lines

| File | Lines |
| ---------------------------------------------- | --------------------------: |
| `deps.py` | 64 |

### API routers, 1,386 lines

| File | Lines |
| -------------------------------------------------------- | ----------------: |
| `alerts.py` | 35 |
| `assistant.py` | 111 |
| `auth.py` | 66 |
| `catalog.py` | 90 |
| `customers.py` | 85 |
| `fills.py` | 231 |
| `intelligence.py` | 152 |
| `public.py` | 341 |
| `purchasing.py` | 151 |
| `stock.py` | 103 |
| `stores.py` | 21 |

### Service layer, 1,971 lines

| File | Lines |
| --------------------------------------------------------- | ---------------: |
| `alerts.py` | 55 |
| `allergy.py` | 200 |
| `fills.py` | 344 |
| `geo.py` | 28 |
| `inventory.py` | 262 |
| `ndc.py` | 124 |
| `purchasing.py` | 317 |
| `ratelimit.py` | 117 |
| `reference_data.py` | 524 |

### Intelligence modules, 2,560 lines

| File | Lines |
| ------------------------------------------------------- | -----------------: |
| `__init__.py` | 6 |
| `assistant.py` | 501 |
| `base.py` | 54 |
| `clinical.py` | 288 |
| `forecasting.py` | 290 |
| `queries.py` | 600 |
| `recall.py` | 360 |
| `risk.py` | 316 |
| `transfers.py` | 145 |

### Database migrations, 686 lines

| File | Lines |
| ------------------------------------------------------------------ | ------: |
| `env.py` | 66 |
| `20261209_1251_baseline_schema.py` | 426 |
| `20261209_1311_recall_records_and_quarantine_provenance.py` | 61 |
| `20261209_1354_store_provenance_from_nppes.py` | 39 |
| `20261209_1612_pharmacologic_classes_on_drugs.py` | 49 |
| `20261209_2330_nadac_acquisition_cost.py` | 45 |

### Tests, 3,391 lines

| File | Lines |
| ------------------------------------------------------------ | ------------: |
| `conftest.py` | 15 |
| `test_alerting.py` | 87 |
| `test_assistant.py` | 415 |
| `test_auth.py` | 192 |
| `test_clinical.py` | 307 |
| `test_clock.py` | 80 |
| `test_fills.py` | 459 |
| `test_forecasting.py` | 166 |
| `test_import_nadac.py` | 120 |
| `test_inventory.py` | 167 |
| `test_ndc.py` | 118 |
| `test_public_lookup.py` | 186 |
| `test_purchasing.py` | 315 |
| `test_ratelimit.py` | 107 |
| `test_recall.py` | 229 |
| `test_reference_data.py` | 428 |

### Frontend root, 2,305 lines

| File | Lines |
| --------------------------------------------------- | ---------------------: |
| `App.tsx` | 132 |
| `api.ts` | 615 |
| `main.tsx` | 20 |
| `styles.css` | 1,322 |
| `theme.css` | 216 |

### Screens, 1,854 lines

| File | Lines |
| -------------------------------------------------------- | ----------------: |
| `Alerts.tsx` | 68 |
| `Ask.tsx` | 299 |
| `Customers.tsx` | 65 |
| `DrugDetail.tsx` | 116 |
| `FindPharmacy.tsx` | 312 |
| `Inventory.tsx` | 83 |
| `Login.tsx` | 63 |
| `Ordering.tsx` | 388 |
| `Queue.tsx` | 309 |
| `Runway.tsx` | 151 |

### Components, 464 lines

| File | Lines |
| ---------------------------------------------------------- | --------------: |
| `DataModePicker.tsx` | 68 |
| `ForecastChart.tsx` | 79 |
| `NetworkPulse.tsx` | 218 |
| `ThemePicker.tsx` | 75 |
| `tristate.ts` | 24 |

### Project root, 125 lines

| File | Lines |
| ------------------------------------------------------------ | ------------: |
| `docker-compose.prod.yml` | 32 |
| `docker-compose.yml` | 60 |
| `frontend/index.html` | 23 |
| `frontend/vite.config.ts` | 10 |

**Total across all listed files: 16,787 lines.**

# 6 · Reading order

For a reviewer with an hour, in this order:

1. **`services/inventory.py`**, the ledger and first-expiry-first-out picking. Everything else sits on it.
2. **`services/fills.py`**, the state machine and the separation of duties.
3. **`ai/queries.py`**, the assistant's security boundary: validate, authorise, audit, execute, in that order.
4. **`ai/forecasting.py`**, the demand series, the clamp to the last complete day, and the backtest.
5. **`api/routes/public.py`**, the three invariants of the public surface, stated as prose at the top of the file and enforced through it.

Those five files are about 2,000 lines and contain nearly every decision this project
is built on.

# 7 · Dependencies

**Backend**, Python 3.12, FastAPI, SQLModel, Alembic, Uvicorn, pandas, httpx, bcrypt,
python-jose, redis. **Database**, PostgreSQL in deployment, SQLite in tests.
**Frontend**, React 18, TypeScript, Vite, React Router. **Containers**, Docker,
nginx, Caddy.

Exact pinned versions are in `backend/requirements.txt` and `frontend/package.json` on
the flash drive.

---

**Author and sole contributor:** Darryl Carpenter. No outside consultants.
**Source:** https://github.com/daintegriit/RxOnHand
