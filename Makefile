.PHONY: setup api web migrate migration test lint check

API := apps/api
WEB := apps/web
VENV := $(API)/.venv/bin

setup: ## Install backend and frontend dependencies
	python3 -m venv $(API)/.venv
	$(VENV)/pip install -e "$(API)[dev]"
	npm --prefix $(WEB) install
	@test -f $(API)/.env || cp $(API)/.env.example $(API)/.env
	@test -f $(WEB)/.env.local || cp $(WEB)/.env.example $(WEB)/.env.local

api: ## Run the API on :8000 with reload
	cd $(API) && .venv/bin/uvicorn app.main:app --reload --port 8000

web: ## Run the web app on :3000
	npm --prefix $(WEB) run dev

migrate: ## Apply database migrations
	cd $(API) && .venv/bin/alembic upgrade head

migration: ## Create a migration: make migration m="add members"
	cd $(API) && .venv/bin/alembic revision --autogenerate -m "$(m)"

test: ## Run all tests
	cd $(API) && .venv/bin/pytest
	npm --prefix $(WEB) test

lint: ## Lint and type-check everything
	cd $(API) && .venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy app tests
	npm --prefix $(WEB) run lint
	npm --prefix $(WEB) run typecheck

check: lint test ## Everything CI runs (except the web build)
