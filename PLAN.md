# Plan

| Milestone | Status | Proof |
|---|---|---|
| M0 Scaffold | done | `make check` |
| M1 Ingest | done | `make fetch`, `tests/test_fetch.py`, `tests/test_parse.py` |
| M2 Silver Iceberg table | done | `tests/test_silver.py` |
| M3 dbt gold | done | `make dbt-local` |
| M4 Airflow and CI | done | `make test-dag`, `make dag`, the `ci` workflow |
| M5 AWS | written and tested offline, **not deployed** | `tests/test_aws.py`, `tests/test_athena_sql.py`, the `terraform` job in CI |
| M6 Hardening | done | "How it fails" in the README |
| Public demo (added to the plan) | done | the `refresh` workflow, every day |
| M7 Every quake since 2006, one incremental model, dbt source freshness | done | `make history`, `tests/test_incremental.py`, `tests/test_freshness.py` |
| M8 A headline for quiet weeks | done | `tests/test_end_to_end.py`, the live page |
| M9 Docker | done | `docker compose up`, the `docker` job in CI |

## Changes from the original plan
- **Airflow runs from its own virtualenv, not from the Astro CLI.** That needs no Docker. The DAG calls the same `make` targets a person would run.
- **dbt-duckdb 1.12 instead of 1.11,** because it was the current release.
- **Three extra gold models:** `fct_quake_site_distance`, so that a run only calculates what changed, `dim_earthquakes`, to count quakes that hit nothing, and `mart_last_7_days_exposure`, because a mart by calendar week cannot answer a question about the past 7 days.
- **`dbt source freshness` instead of a Python check.** Both had the same limit of 26 hours, and one is enough.
- **Only one incremental model.** Each one needs a guard of its own, and the others are small enough to rebuild on every run.
- **A dashboard and a daily job,** so that anyone can see the result without installing anything.

## Next
1. After the merge, load the history once: Actions > refresh > Run workflow, with the box ticked. Then delete this line.
2. Deploy to AWS. Each command needs an explicit yes. Then write down what it really cost.
3. Replace the radius rule with USGS ShakeMap intensities at each site.
4. Replay only new raw files once a full replay takes longer than a minute. With the history it takes 5 seconds.
