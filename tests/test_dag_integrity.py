import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("AIRFLOW_HOME", tempfile.mkdtemp())  # importing airflow would create ~/airflow
pytest.importorskip("airflow", reason="Airflow has its own virtualenv: run `make test-dag`")

from airflow.dag_processing.dagbag import DagBag


@pytest.fixture(scope="module")
def bag():
    return DagBag(dag_folder=Path(__file__).parent.parent / "dags")


@pytest.fixture(scope="module")
def dag(bag):
    return bag.dags["quake_exposure_daily"]


def test_the_dag_loads_without_import_errors_or_cycles(bag):
    assert bag.import_errors == {}  # Airflow reports a cycle here too
    assert set(bag.dags) == {"quake_exposure_daily"}


def test_tasks_run_in_order(dag):
    assert {t.task_id: t.downstream_task_ids for t in dag.tasks} == {
        "fetch": {"load_silver"},
        "load_silver": {"dbt_build"},
        "dbt_build": {"data_checks"},
        "data_checks": set(),
    }


def test_each_task_runs_its_make_target(dag):
    assert {t.task_id: t.python_callable() for t in dag.tasks} == {
        "fetch": "make fetch",
        "load_silver": "make silver",
        "dbt_build": "make dbt-local",
        "data_checks": "make data-checks",
    }


def test_retries_and_schedule(dag):
    assert {t.task_id: t.retries for t in dag.tasks} == {
        "fetch": 2,
        "load_silver": 2,
        "dbt_build": 2,
        "data_checks": 0,
    }
    assert (dag.schedule, dag.catchup, dag.max_active_runs) == ("@daily", False, 1)
