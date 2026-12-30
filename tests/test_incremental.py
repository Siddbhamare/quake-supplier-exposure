"""A run that only compares the changed quakes must end with the same tables as a rebuild from nothing."""

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from silver.catalog import open_table
from silver.load import load, raw_files

REPO = Path(__file__).parent.parent
TEMPLATE = json.loads((REPO / "tests" / "fixtures" / "usgs_sample_20261225.json").read_text())["features"][0]
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
TABLES = [
    "dim_earthquakes",
    "fct_quake_nearest_site",
    "fct_site_quake_exposure",
    "mart_weekly_supplier_exposure",
    "mart_last_7_days_exposure",
]

FORT_WAYNE = (41.0793, -85.1394)  # SUP-001
PORTLAND = (45.5152, -122.6784)  # SUP-005
NORTH_OF_PORTLAND = (47.5152, -122.6784)  # 222 km away: outside 100 km, inside 300 km
CAMPINAS = (-22.9056, -47.0608)  # PLT-03
COLUMBUS = (39.9612, -82.9988)  # PLT-01
NOWHERE = (-60.0, 0.0)  # no site within 600 km


def quake(
    event_id: str, day: int, place: tuple[float, float], magnitude: float = 5.0, revision: int = 0
) -> dict:
    """An earthquake at noon on a day in December 2026."""
    time = (datetime(2026, 12, day, 12, tzinfo=UTC) - EPOCH) // timedelta(milliseconds=1)
    feature = json.loads(json.dumps(TEMPLATE)) | {"id": event_id}
    feature["properties"] |= {"mag": magnitude, "time": time, "updated": time + revision}
    feature["geometry"]["coordinates"] = [place[1], place[0], 10.0]
    return feature


FIRST_DAY = [
    quake("stays", 14, FORT_WAYNE),
    quake("moves_away", 15, PORTLAND),
    quake("gets_stronger", 16, NORTH_OF_PORTLAND, magnitude=5.4),
    quake("withdrawn", 17, CAMPINAS),
    quake("far_from_everything", 18, NOWHERE),
]
SECOND_DAY = [
    quake("stays", 14, FORT_WAYNE),
    quake("moves_away", 15, NOWHERE, revision=1),
    quake("gets_stronger", 16, NORTH_OF_PORTLAND, magnitude=5.5, revision=1),
    quake("listed_late", 17, CAMPINAS),
    quake("far_from_everything", 18, NOWHERE),
    quake("new", 19, COLUMBUS),
]


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """A copy of the dbt project, whose seeds a test may change."""
    monkeypatch.setenv("SILVER_CATALOG", "local")  # never the real table, even if the AWS variables are set
    monkeypatch.setenv("WAREHOUSE", str(tmp_path / "warehouse"))
    shutil.copytree(
        REPO / "dbt", tmp_path / "dbt", ignore=shutil.ignore_patterns("target", "logs", ".user.yml")
    )
    return tmp_path


def save(features: list[dict], root: Path, day: int) -> None:
    path = root / "raw" / "usgs" / f"dt=2026-12-{day}" / "060000.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"features": features}))


def build(root: Path, *databases: str) -> list[int]:
    """Load silver once, then run dbt on each database. Returns how many quakes each run compared."""
    table = open_table()
    load(raw_files(str(root / "raw")), table)
    runs = []
    for database in databases:
        out = root / database
        env = os.environ | {
            "SILVER_METADATA": table.metadata_location,
            "DUCKDB_PATH": f"{out}.duckdb",
            "DBT_TARGET_PATH": str(out / "target"),
            "DBT_LOG_PATH": str(out / "logs"),
        }
        dbt = [str(Path(sys.executable).parent / "dbt"), "build", "--target", "local"]
        where = ["--project-dir", str(root / "dbt"), "--profiles-dir", str(root / "dbt")]
        runs.append((out, subprocess.Popen([*dbt, *where], env=env, stdout=subprocess.PIPE, text=True)))
    compared = []
    for out, run in runs:
        printed, _ = run.communicate()
        assert run.returncode == 0, printed
        results = json.loads((out / "target" / "run_results.json").read_text())["results"]
        model = next(r for r in results if r["unique_id"].endswith(".fct_quake_nearest_site"))
        compared.append(model["adapter_response"]["rows_affected"])
    return compared


def tables(root: Path, database: str) -> dict[str, list[tuple]]:
    with duckdb.connect(str(root / f"{database}.duckdb"), read_only=True) as con:
        return {t: con.execute(f"select * from gold.{t} order by all").fetchall() for t in TABLES}  # noqa: S608


def test_comparing_only_what_changed_gives_the_same_tables_as_a_rebuild(project):
    save(FIRST_DAY, project, day=20)
    assert build(project, "daily") == [5]

    save(SECOND_DAY, project, day=21)
    # Only moves_away, gets_stronger, listed_late and new. A rebuild compares all six.
    assert build(project, "daily", "rebuilt") == [4, 6]
    daily = tables(project, "daily")
    assert daily == tables(project, "rebuilt")
    exposed = {(row[0], row[1]) for row in daily["fct_site_quake_exposure"]}
    assert ("gets_stronger", "SUP-005") in exposed
    assert not {event_id for event_id, _ in exposed} & {"moves_away", "withdrawn", "far_from_everything"}

    # A supplier moves. No quake changed, but every distance to that supplier did.
    suppliers = project / "dbt" / "seeds" / "suppliers.csv"
    suppliers.write_text(suppliers.read_text().replace("45.5152,-122.6784", "-60.0,0.0"))
    assert build(project, "daily", "rebuilt_after_move") == [6, 6]
    assert tables(project, "daily") == tables(project, "rebuilt_after_move")
