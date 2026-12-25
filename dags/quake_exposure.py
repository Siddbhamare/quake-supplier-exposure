"""fetch >> load_silver >> dbt_build >> data_checks, once a day.

Each task runs the make target a person would run. The DAG does not import the pipeline: Airflow
needs its own virtualenv, because its constraints file rules out dbt-core.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.sdk import dag, task

RUN = {
    "cwd": str(Path(__file__).resolve().parent.parent),
    "env": {"RUN_ID": "{{ run_id }}"},  # one id in the logs of all four tasks
    "append_env": True,
}


@dag(
    schedule="@daily",
    start_date=datetime(2026, 1, 1, tzinfo=UTC),
    catchup=False,  # the feed only holds the past 7 days, so an old run has nothing to fetch
    max_active_runs=1,  # one writer at a time for the Iceberg table
    default_args={"retries": 2, "retry_delay": timedelta(minutes=1)},
)
def quake_exposure_daily():
    @task.bash(**RUN)
    def fetch() -> str:
        return "make fetch"

    @task.bash(**RUN)
    def load_silver() -> str:
        return "make silver"

    @task.bash(**RUN)
    def dbt_build() -> str:
        return "make dbt-local"

    # Bad data stays bad, so a retry would only delay the alarm.
    @task.bash(retries=0, **RUN)
    def data_checks() -> str:
        return "make data-checks"

    fetch() >> load_silver() >> dbt_build() >> data_checks()


quake_exposure_daily()
