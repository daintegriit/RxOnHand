.PHONY: setup docker-env migrate migration downgrade reset import-reference import-nadac \
	seed api web test up down logs docker-seed

setup:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	cd frontend && npm install
	cp -n .env.example backend/.env || true

# Fill .env.docker with freshly generated secrets. Never prints them.
docker-env:
	@test -f .env.docker || cp .env.docker.example .env.docker
	@python3 -c "import pathlib,re,secrets; \
p=pathlib.Path('.env.docker'); s=p.read_text(); \
s=re.sub(r'^JWT_SECRET=.*$$','JWT_SECRET='+secrets.token_urlsafe(48),s,flags=re.M); \
s=re.sub(r'^POSTGRES_PASSWORD=.*$$','POSTGRES_PASSWORD='+secrets.token_urlsafe(24),s,flags=re.M); \
p.write_text(s); print('.env.docker: secrets generated')"

# Apply every migration up to head. Safe to run repeatedly; run it after every pull.
migrate:
	cd backend && . .venv/bin/activate && alembic upgrade head

# Generate a migration from model changes:  make migration m="add recall table"
# Always read the generated file before committing it — autogenerate misses
# column renames (it sees a drop plus an add) and server-side defaults.
migration:
	@test -n "$(m)" || (echo 'Usage: make migration m="what changed"'; exit 1)
	cd backend && . .venv/bin/activate && alembic revision --autogenerate -m "$(m)"

downgrade:
	cd backend && . .venv/bin/activate && alembic downgrade -1

# Throw the local database away and rebuild it from migrations + seed data.
# This is for the demo dataset only; it is not an upgrade path.
reset:
	rm -f backend/rxonhand.db
	$(MAKE) migrate
	$(MAKE) seed

# Pull real acquisition costs from the CMS NADAC weekly file. The URL is
# discovered from the CMS catalogue because every weekly file is dated and
# there is no "latest" alias. Safe to re-run; it only writes the price
# fields, so it does not disturb seeded inventory. If CMS is unreachable,
# download the CSV by hand and pass it:
#   cd backend && . .venv/bin/activate && python -m app.import_nadac --file ~/Downloads/nadac.csv
import-nadac:
	cd backend && . .venv/bin/activate && python -m app.import_nadac

# Pull real pharmacy sites (NPPES + Census geocoder) and real drug products
# (openFDA NDC directory). Slow and rate-limited; `make seed` keeps whatever
# this imported, so it only needs running once.
import-reference:
	cd backend && . .venv/bin/activate && python -m app.import_reference \
		--states $(or $(states),NJ NY CT) --stores $(or $(stores),24) --per-city $(or $(percity),1)

# make seed days=180   — shorter history for a larger chain
seed:
	cd backend && . .venv/bin/activate && python -m app.seed $(if $(days),--days $(days),)

api:
	cd backend && . .venv/bin/activate && uvicorn app.main:app --reload --port 8017

web:
	cd frontend && npm run dev

test:
	cd backend && . .venv/bin/activate && pytest -q

# --- the container stack -------------------------------------------------
#
# Every compose command needs --env-file .env.docker, `down` and `logs`
# included: the compose file declares POSTGRES_PASSWORD and JWT_SECRET as
# required, so without it even stopping the stack fails on an interpolation
# error. These targets carry the flag so it cannot be forgotten.
#
# Serves the built frontend through nginx with /api proxied on the same
# origin, which is the shape the deploy has. `make api` + `make web` is the
# editing loop; this is the checking loop.

COMPOSE = docker compose --env-file .env.docker

up:
	$(COMPOSE) up -d --build
	@echo
	@echo "RxOnHand is at http://localhost:$${WEB_PORT:-8080}"
	@echo "Logs: make logs    Stop: make down"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

# The container stack has its own Postgres, which is NOT backend/rxonhand.db.
# Nothing imported locally is in it. This fills it the same way the server
# will be filled after the deploy.
docker-seed:
	$(COMPOSE) exec api python -m app.import_reference --states NJ NY CT --stores 24 --per-city 1
	$(COMPOSE) exec api python -m app.import_nadac
	$(COMPOSE) exec api python -m app.seed
