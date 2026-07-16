.PHONY: bootstrap api web install-backend install-frontend

install-backend:
	cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt

install-frontend:
	cd frontend && npm install

bootstrap:
	cd backend && . .venv/bin/activate && python scripts/bootstrap.py

api:
	cd backend && . .venv/bin/activate && uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

web:
	cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
