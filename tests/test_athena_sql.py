"""The dbt models are built on DuckDB, so check that they are also valid Athena SQL. Needs no AWS access."""

import re

import pytest
import sqlglot
from dbt.cli.main import dbtRunner

# sqlglot's Athena parser accepts these, but Athena does not.
DUCKDB_ONLY = re.compile(r"::|\binterval\s+\d|\binterval\s+'\d+\s+\w+'|\bgroup\s+by\s+all\b", re.IGNORECASE)


def problems(sql: str) -> list[str]:
    sqlglot.parse_one(sql, read="athena")  # raises ParseError, for example on QUALIFY
    return DUCKDB_ONLY.findall(sql)


def test_compiled_models_and_tests_are_athena_sql(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("ATHENA_RESULTS", "s3://example/athena-results/")
    monkeypatch.setenv("ATHENA_GOLD", "s3://example/gold/")
    monkeypatch.setenv("DBT_LOG_PATH", str(tmp_path / "logs"))
    where = ["--project-dir", "dbt", "--profiles-dir", "dbt", "--target-path", str(tmp_path)]
    result = dbtRunner().invoke(["compile", "--target", "athena", "--no-populate-cache", *where])
    assert result.success, result.exception
    files = list((tmp_path / "compiled").rglob("*.sql"))
    assert len([f for f in files if "models" in f.parts and f.suffix == ".sql"]) >= 5
    assert {f.name: found for f in files if (found := problems(f.read_text()))} == {}


@pytest.mark.parametrize(
    "sql",
    [
        "select '1'::int",
        "select interval 7 day",
        "select interval '7 days'",
        "select x, count(*) from t group by all",
    ],
)
def test_duckdb_only_syntax_is_caught(sql):
    assert problems(sql)
