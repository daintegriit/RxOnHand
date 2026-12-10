.PHONY: setup docker-env migrate migration downgrade reset import-reference import-nadac seed api web test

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
	rm -f backend/rxpulse.db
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
