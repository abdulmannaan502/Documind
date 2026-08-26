.PHONY: help up down build logs ps \
        backend-install backend-run backend-test backend-init-db backend-migrate backend-migration backend-seed-user \
        frontend-install frontend-dev frontend-build \
        clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

## --- Docker Compose (full stack) ---

up: ## Start the full stack (backend, frontend, postgres, redis, qdrant)
	docker compose up --build

down: ## Stop the full stack
	docker compose down

build: ## Build all service images
	docker compose build

logs: ## Tail logs for all services
	docker compose logs -f

ps: ## Show status of running services
	docker compose ps

## --- Backend (local, without Docker) ---

backend-install: ## Install backend dependencies into the active venv
	pip install -r backend/requirements-dev.txt

backend-run: ## Run the backend dev server locally
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

backend-test: ## Run backend tests
	cd backend && pytest -v

backend-init-db: ## Quick create_all() for a disposable local/test DB — NOT for staging/production, use backend-migrate
	cd backend && python -m app.db.init_db

backend-migrate: ## Apply all Alembic migrations (the authoritative schema mechanism)
	cd backend && alembic upgrade head

backend-migration: ## Autogenerate a new Alembic migration from model changes; usage: make backend-migration name="add foo"
	cd backend && alembic revision --autogenerate -m "$(name)"

backend-seed-user: ## Create a development user; usage: make backend-seed-user email=dev@example.com password="a-fine-password"
	cd backend && python scripts/seed_dev_user.py --email "$(email)" --password "$(password)"

## --- Frontend (local, without Docker) ---

frontend-install: ## Install frontend dependencies
	cd frontend && npm install

frontend-dev: ## Run the frontend dev server locally
	cd frontend && npm run dev

frontend-build: ## Type-check and build the frontend for production
	cd frontend && npm run build

## --- Housekeeping ---

clean: ## Remove containers, volumes, and build artifacts
	docker compose down -v
	rm -rf backend/**/__pycache__ backend/.pytest_cache
	rm -rf frontend/dist frontend/node_modules
