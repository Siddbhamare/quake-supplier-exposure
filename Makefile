# Run everything from the repo root. RAW_ROOT, WAREHOUSE, DUCKDB_PATH and SITE_DATA move the outputs.
.DEFAULT_GOAL := help
.PHONY: help setup lint test test-dag check fetch backfill silver dbt-local data-checks export docs run-local \
	serve dag airflow lambda

DBT := --target local --project-dir dbt --profiles-dir dbt

AIRFLOW_VERSION := 3.4.1
AIRFLOW := AIRFLOW_HOME=$(CURDIR)/airflow_home AIRFLOW__CORE__DAGS_FOLDER=$(CURDIR)/dags \
	AIRFLOW__CORE__LOAD_EXAMPLES=False AIRFLOW__USAGE_DATA_COLLECTION__ENABLED=False .venv-airflow/bin/airflow

help: ## list the commands
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-12s %s\n", $$1, $$2}'

setup: ## install Python 3.12 and the locked packages into .venv
	uv sync

lint: ## ruff
	uv run ruff check .
	uv run ruff format --check .

test: ## pytest, including the full pipeline with dbt build on a committed USGS snapshot
	uv run pytest -q

test-dag: .venv-airflow ## DAG integrity tests, in Airflow's own virtualenv
	.venv-airflow/bin/python -m pytest -q tests/test_dag_integrity.py

check: lint test test-dag ## what CI runs

fetch: ## save the live USGS 7-day feed to data/raw
	uv run python -m ingest.fetch

backfill: ## once: save the past 10 weeks, so the weekly trend has history
	uv run python -m ingest.fetch --backfill-weeks 10

silver: ## replay every raw file into the Iceberg table
	uv run python -m silver.load --all

dbt-local: ## dbt build on DuckDB
	SILVER_METADATA=$$(uv run python -m silver.catalog) uv run dbt build $(DBT)

data-checks: ## fail on 0 rows or data older than 26 hours
	uv run python -m checks.data_checks

export: ## gold tables to site/data/dashboard.json
	uv run python -m publish.export

docs: ## dbt docs as one file in site/dbt. Run it after export: it overwrites dbt's test results
	SILVER_METADATA=$$(uv run python -m silver.catalog) uv run dbt docs generate --static $(DBT)
	mkdir -p site/dbt && cp dbt/target/static_index.html site/dbt/index.html

run-local: fetch silver dbt-local data-checks export ## end to end on live USGS data, local files only

serve: ## the dashboard on http://localhost:8000
	python3 -m http.server 8000 --bind 127.0.0.1 --directory site

.venv-airflow:
	uv venv --python 3.12 .venv-airflow
	uv pip install --python .venv-airflow apache-airflow==$(AIRFLOW_VERSION) pytest==9.2.0 --constraint \
		https://raw.githubusercontent.com/apache/airflow/constraints-$(AIRFLOW_VERSION)/constraints-3.12.txt

dag: .venv-airflow ## run the Airflow DAG once, on live USGS data
	$(AIRFLOW) db migrate
	$(AIRFLOW) dags test quake_exposure_daily

airflow: .venv-airflow ## Airflow with its web page on http://localhost:8080 (it prints a login)
	$(AIRFLOW) standalone

lambda: ## build infra/build/lambda.zip from ingest/ and the versions in uv.lock
	rm -rf infra/build && mkdir -p infra/build/lambda
	uv export -q --frozen --only-group lambda -o infra/build/requirements.txt
	uv pip install -q --target infra/build/lambda --python-version 3.12 \
		--python-platform x86_64-manylinux2014 --only-binary :all: -r infra/build/requirements.txt
	cp -r ingest infra/build/lambda/
	cd infra/build/lambda && zip -qr ../lambda.zip . -x '*__pycache__*'
