.PHONY: setup seed api web test fmt

setup:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	cd frontend && npm install
	cp -n .env.example backend/.env || true

seed:
	cd backend && . .venv/bin/activate && python -m app.seed

api:
	cd backend && . .venv/bin/activate && uvicorn app.main:app --reload --port 8017

web:
	cd frontend && npm run dev

test:
	cd backend && . .venv/bin/activate && pytest -q
