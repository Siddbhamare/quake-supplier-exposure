# Run everything from the repo root. RAW_ROOT, WAREHOUSE, DUCKDB_PATH and SITE_DATA move the outputs.
.DEFAULT_GOAL := help
.NOTPARALLEL: # the steps of a run depend on each other, whatever MAKEFLAGS says
.PHONY: help setup lint test test-dag check fetch backfill history silver dbt-local data-checks export docs run-local \
	serve dag airflow lambda

# One id in the log lines of every step. GitHub Actions and Airflow set their own.
export RUN_ID := $(or $(RUN_ID),local-$(shell date -u +%Y%m%dT%H%M%SZ))

DBT := --target local --project-dir dbt --profiles-dir dbt

AIRFLOW_VERSION := 3.4.1
# `airflow standalone` starts its parts by the name `airflow`, so it must be on the PATH
AIRFLOW := PATH="$(CURDIR)/.venv-airflow/bin:$$PATH" AIRFLOW_HOME=$(CURDIR)/airflow_home AIRFLOW__CORE__DAGS_FOLDER=$(CURDIR)/dags \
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

test-dag: .venv-airflow/bin/airflow ## DAG integrity tests, in Airflow's own virtualenv
	.venv-airflow/bin/python -m pytest -q tests/test_dag_integrity.py

check: lint test test-dag ## what CI runs

fetch: ## save the live USGS 7-day feed to data/raw
	uv run python -m ingest.fetch

backfill: ## save the past 10 weeks: the first time, once a week, and after a break of more than 7 days
	uv run python -m ingest.fetch --backfill-weeks 10

history: ## save every quake since 2006, one request a year: only once, about 110 MB
	uv run python -m ingest.fetch --history-from 2006

silver: ## make the Iceberg table equal to a replay of every raw file
	uv run python -m silver.load

dbt-local: ## dbt build on DuckDB
	SILVER_METADATA=$$(uv run python -m silver.catalog) uv run dbt build $(DBT)

data-checks: ## fail on 0 rows or data older than 26 hours (dbt source freshness)
	SILVER_METADATA=$$(uv run python -m silver.catalog) uv run dbt source freshness $(DBT)

export: ## gold tables to site/data/dashboard.json
	uv run python -m publish.export

docs: ## dbt docs as one file in site/dbt
	SILVER_METADATA=$$(uv run python -m silver.catalog) uv run dbt docs generate --static $(DBT) --target-path target/docs
	mkdir -p site/dbt && cp dbt/target/docs/static_index.html site/dbt/index.html

run-local: fetch silver dbt-local data-checks export docs ## end to end on live USGS data, local files only

serve: ## the dashboard on http://localhost:8000
	uv run python -m http.server 8000 --bind 127.0.0.1 --directory site

.venv-airflow/bin/airflow:
	uv venv --clear --python 3.12 .venv-airflow
	uv pip install --python .venv-airflow apache-airflow==$(AIRFLOW_VERSION) pytest==9.2.0 --constraint \
		https://raw.githubusercontent.com/apache/airflow/constraints-$(AIRFLOW_VERSION)/constraints-3.12.txt

dag: .venv-airflow/bin/airflow ## run the Airflow DAG once, on live USGS data
	$(AIRFLOW) db migrate
	$(AIRFLOW) dags test quake_exposure_daily

airflow: .venv-airflow/bin/airflow ## Airflow with its web page on http://localhost:8080 (it prints a login)
	$(AIRFLOW) standalone

lambda: ## build infra/build/lambda.zip from ingest/ and the versions in uv.lock
	rm -rf infra/build && mkdir -p infra/build/lambda
	uv export -q --frozen --only-group lambda -o infra/build/requirements.txt
	uv pip install -q --target infra/build/lambda --python-version 3.12 \
		--python-platform x86_64-manylinux2014 --only-binary :all: -r infra/build/requirements.txt
	cp -r ingest infra/build/lambda/
	cd infra/build/lambda && zip -qr ../lambda.zip . -x '*__pycache__*'
