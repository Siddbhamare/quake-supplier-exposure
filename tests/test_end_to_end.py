"""The whole pipeline on a committed USGS snapshot, against a calculation that shares no code with it."""

import csv
import json
import math
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent
RAW = REPO / "tests" / "fixtures" / "raw"
FETCHED_AT = datetime(2026, 12, 25, 22, 41, 52, tzinfo=UTC)
FEED = json.loads((RAW / "usgs" / "dt=2026-12-25" / "224152.json").read_text())["features"]


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("pipeline")
    env = os.environ | {
        "RAW_ROOT": str(RAW),
        "WAREHOUSE": str(out / "warehouse"),
        "DUCKDB_PATH": str(out / "quake.duckdb"),
        "DBT_TARGET_PATH": str(out / "target"),
        "DBT_LOG_PATH": str(out / "logs"),
        "SITE_DATA": str(out / "dashboard.json"),
    }
    run = subprocess.run(
        ["make", "silver", "dbt-local", "export"], cwd=REPO, env=env, capture_output=True, text=True
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads((out / "dashboard.json").read_text())


def seed(name: str) -> list[dict]:
    with open(REPO / "dbt" / "seeds" / f"{name}.csv", newline="") as f:
        return list(csv.DictReader(f))


def chord_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance from the straight line through the earth, not the haversine formula used in dbt."""

    def on_sphere(lat, lon):
        lat, lon = math.radians(lat), math.radians(lon)
        return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)

    return 2 * 6371.0088 * math.asin(math.dist(on_sphere(lat1, lon1), on_sphere(lat2, lon2)) / 2)


def expected_exposure() -> dict[str, dict]:
    """Every site with at least one quake in range, straight from the raw feed and the two CSV files."""
    sites = {s.get("supplier_id") or s["plant_id"]: s for s in seed("plants") + seed("suppliers")}
    hits: dict[str, dict] = {}
    for site_id, site in sites.items():
        for quake in FEED:
            magnitude, (lon, lat, _) = quake["properties"]["mag"], quake["geometry"]["coordinates"]
            radius = 600 if magnitude >= 6.5 else 300 if magnitude >= 5.5 else 100
            km = chord_km(lat, lon, float(site["latitude"]), float(site["longitude"]))
            if km <= radius:
                hit = hits.setdefault(site_id, {"count": 0, "magnitude": 0, "km": math.inf})
                hit["count"] += 1
                hit["magnitude"] = max(hit["magnitude"], magnitude)
                hit["km"] = min(hit["km"], km)
    return hits


def test_exposed_sites_match_the_independent_calculation(dashboard):
    expected = expected_exposure()
    actual = {s["site_id"]: s for s in dashboard["sites"] if s["exposed"]}
    assert actual.keys() == expected.keys() == {"SUP-034"}
    for site_id, hit in expected.items():
        assert actual[site_id]["quake_count"] == hit["count"]
        assert actual[site_id]["max_magnitude"] == hit["magnitude"]
        assert actual[site_id]["min_distance_km"] == pytest.approx(hit["km"], abs=0.06)


def test_headline_numbers(dashboard):
    suppliers = seed("suppliers")
    spend = {s["supplier_id"]: int(s["annual_spend_usd_synthetic"]) for s in suppliers}
    assert dashboard["kpis"] == {
        "quakes": len(FEED),
        "plants_exposed": 0,
        "plants_total": 10,
        "suppliers_exposed": 1,
        "suppliers_total": 48,
        "spend_exposed_usd_synthetic": spend["SUP-034"],
        "spend_total_usd_synthetic": sum(spend.values()),
    }
    assert dashboard["as_of_utc"] == FETCHED_AT.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_weekly_history_counts_every_quake_and_marks_the_running_week(dashboard):
    weeks = dashboard["weekly"]
    assert [w["week_start"] for w in weeks] == ["2026-12-14", "2026-12-21"]
    assert [w["in_progress"] for w in weeks] == [False, True]
    assert sum(w["quakes"] for w in weeks) == len(FEED)
    assert sum(w["spend_exposed_usd_synthetic"] for w in weeks) == 4_700_000


def test_every_dbt_test_passed(dashboard):
    dbt = dashboard["pipeline"]["dbt"]
    assert dbt["tests_passed"] == dbt["tests_total"] > 0
    assert dbt["models_built"] == 5
