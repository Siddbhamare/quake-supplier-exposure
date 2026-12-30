# Project: quake-supplier-exposure
Purpose: Answer "Which plants and tier-1 suppliers were near an M4.5+ earthquake in the past 7 days, and how much synthetic annual spend is exposed?" using the USGS 4.5_week GeoJSON feed and a self-made, clearly labeled synthetic supplier table.

## My coding rules (always)
- State assumptions and ask before guessing.
- Write the smallest thing that works.
- Change only what the task needs.
- Set a check, such as a failing test, and iterate until it passes.

## Stack and versions (exact pins live in pyproject.toml and uv.lock)
- Python 3.12 managed with uv
- apache-airflow 3.4.x (local only, in its own virtualenv `.venv-airflow`). Airflow never shares a virtualenv with dbt.
- dbt-core 1.12.x, dbt-duckdb 1.12.x (local), dbt-athena 1.11.x (AWS). Do NOT use dbt v2 (Rust).
- pyiceberg[sql-sqlite,pyarrow,glue,s3fs] 0.12.x; Iceberg format version 2
- boto3, requests, pytest, ruff
- Docs: Airflow https://airflow.apache.org/docs/ | dbt https://docs.getdbt.com | PyIceberg https://py.iceberg.apache.org/ | USGS feed https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php | Athena limits https://docs.aws.amazon.com/athena/latest/ug/workgroups-setting-control-limits-cloudwatch.html

## Layout
ingest/ (fetch + parse), silver/ (PyIceberg writes), dbt/ (models, seeds, tests), dags/ (Airflow), publish/ (gold -> JSON for the site), site/ (static dashboard), infra/ (Terraform for AWS), tests/, docs/

## Commands
- make setup | make test (pytest) | make lint (ruff) | make dbt-local (dbt build --target local) | make check (lint + test, including dbt build on the committed fixture + DAG tests) | make run-local (end-to-end on live USGS data, local files) | make history (every quake since 2006, once) | docker compose up (run-local and the page, in a container)

## Data facts Claude cannot see
- USGS times are epoch milliseconds UTC. GeoJSON coordinates are [longitude, latitude, depth_km].
- USGS revises events: dedupe on event_id keeping the latest `updated`. It also withdraws them.
- fct_quake_site_distance is incremental. After any change to it, tests/test_incremental.py must still show the same tables as a rebuild.
- Supplier spend is synthetic. Column names must say `_synthetic`. Never present it as real.
- Exposure radii (100/300/600 km by magnitude band) are a project assumption; say so in docs.

## Security rules
- Never write secrets, keys, account IDs or tokens into code, docs or tests. Use AWS named profiles or environment variables.
- Never read .env or ~/.aws/credentials.
- S3 buckets private, Block Public Access on, encryption on.

## Cost rules
- Develop locally first. Do not create, start or modify any AWS resource without my explicit "yes" for that exact command.
- Before any AWS step, print the resources it will create and the expected monthly cost range, with a source.
- Athena workgroup must have a per-query data scanned limit (start at 100 MB). Lambda reserved concurrency = 1.
- Never create Redshift, Glue jobs, NAT gateways, EC2 or MWAA unless I approve in writing.

## Honesty rules
- Never invent metrics, row counts, runtimes, costs or test results. Only report numbers printed by a command you ran in this session, and show the command.
- In docs, write "not measured yet" until a measured value exists.

## Definition of done (every milestone)
- make check passes and you show the output
- New code has tests; no skipped tests without a written reason
- No secrets (run: git diff | grep -Ei "aws_secret|AKIA|password" returns nothing but the fake key `testing` in tests/conftest.py)
- PLAN.md updated with what changed and what is next
