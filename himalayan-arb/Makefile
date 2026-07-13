# himalayan-arb — developer entrypoints.
#
# Convention: every task is idempotent and safe to re-run.  No task writes
# outside the repo root.  Ask before running `clean` if you have local DB data
# you care about (it will wipe data/*.db).

PYTHON  ?= python
PIP     ?= pip
SOURCE  ?= spices_board

.PHONY: help bootstrap init-db ingest ingest-live ingest-fixture ingest-dry seed-synthetic forecast dashboard scheduler test lint format demo demo-offline clean

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
	 | awk 'BEGIN{FS=":.*?## "}{printf "  \033[1m%-14s\033[0m %s\n", $$1, $$2}'

bootstrap:  ## Install the package + dev deps in editable mode
	$(PIP) install -e '.[dev]'

init-db:  ## Create tables and seed reference data (P2/P5)
	$(PYTHON) -m scripts.init_db

ingest:  ## Run the Spices Board ingestion job (LIVE fetch)
	$(PYTHON) -m scripts.run_ingestion

ingest-live:  ## Run a live ingestion for SOURCE=<name> (default: spices_board)
	$(PYTHON) -m scripts.run_ingestion --source $(SOURCE)

ingest-dry:  ## Fetch + parse SOURCE=<name> without persisting (dry-run)
	$(PYTHON) -m scripts.run_ingestion --source $(SOURCE) --dry-run

ingest-fixture:  ## Run ingestion from the local fixture HTML (offline demo)
	$(PYTHON) -m scripts.run_ingestion_from_fixture

backfill:  ## Backfill historical prices from the Spices Board archive (PAGES=30)
	$(PYTHON) -m scripts.backfill_spices_board --pages $(or $(PAGES),30)

scheduler:  ## Run the local-dev polling scheduler (LOCAL ONLY — AWS uses EventBridge)
	$(PYTHON) -m worker.scheduler

seed-synthetic:  ## Seed 60 days of DEMO-ONLY synthetic history (seed=42)
	$(PYTHON) -m scripts.seed_synthetic_history

forecast:  ## Generate the rules-based forecast (P3/P5)
	$(PYTHON) -m scripts.run_forecast

dashboard:  ## Launch the Streamlit dashboard on :8501 (P5)
	streamlit run dashboard/app.py

test:  ## Run the full test suite
	pytest -v

lint:  ## Ruff lint + format check
	ruff check .
	ruff format --check .

format:  ## Auto-format with ruff
	ruff format .

# Full MVP-Zero end-to-end: bootstrap the DB, pull today's prices, forecast, then serve.
demo: init-db ingest forecast dashboard  ## Full MVP-Zero end-to-end (LIVE fetch)

demo-offline: init-db ingest-fixture seed-synthetic forecast dashboard  ## Full MVP-Zero E2E using the local fixture (no live HTTP)

clean:  ## Remove caches and local SQLite artefacts
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name '__pycache__' -exec rm -rf {} +
	rm -f data/*.db data/*.db-journal
