"""`make data-checks` stops a run whose data is old or missing."""

import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).parent.parent
FEED = (REPO / "tests" / "fixtures" / "usgs_sample_20261225.json").read_text()


def start(root: Path, age: timedelta | None) -> subprocess.Popen:
    """Run the check on a table loaded from one raw file of this age, or on an empty table."""
    steps = ["data-checks"]
    if age:
        fetched_at = datetime.now(UTC) - age
        path = root / "raw" / "usgs" / f"{fetched_at:dt=%Y-%m-%d}" / f"{fetched_at:%H%M%S}.json"
        path.parent.mkdir(parents=True)
        path.write_text(FEED)
        steps = ["silver", "data-checks"]
    env = os.environ | {
        "SILVER_CATALOG": "local",
        "RAW_ROOT": str(root / "raw"),
        "WAREHOUSE": str(root / "warehouse"),
        "DUCKDB_PATH": str(root / "quake.duckdb"),
        "DBT_TARGET_PATH": str(root / "target"),
        "DBT_LOG_PATH": str(root / "logs"),
    }
    return subprocess.Popen(["make", *steps], cwd=REPO, env=env, stdout=subprocess.PIPE, text=True)


def test_old_or_missing_data_stops_the_run(tmp_path):
    runs = {
        "a day old": start(tmp_path / "a", timedelta(hours=25)),
        "a missed run": start(tmp_path / "b", timedelta(hours=27)),
        "an empty table": start(tmp_path / "c", None),
    }
    printed = {name: run.communicate()[0] for name, run in runs.items()}
    assert {name for name, run in runs.items() if run.returncode == 0} == {"a day old"}, printed
    assert {name for name, text in printed.items() if "ERROR STALE" in text} == {
        "a missed run",
        "an empty table",
    }
