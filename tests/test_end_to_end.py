"""The whole pipeline on three saved USGS files, against a calculation that shares no code with it."""

import csv
import json
import math
import os
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent
RAW = REPO / "tests" / "fixtures" / "raw"


def features(path: str) -> list[dict]:
    return json.loads((RAW / "usgs" / path).read_text())["features"]


# The live feed of 25 December
FEED = features("dt=2026-12-25/224152.json")
FETCHED_AT = datetime(2026, 12, 25, 22, 41, 52, tzinfo=UTC)
# Two older answers of the event API, filed as if fetched the day after.
# 3 and 4 June: an M4.45 and an M4.48, which USGS counts as M4.5.
# 28 to 30 November: two quakes near one supplier on one day (SUP-011), and an M6.8 near a plant only.
OLDER = features("dt=2026-06-05/060000.json") + features("dt=2026-12-01/060000.json")


@pytest.fixture(scope="module")
def dashboard(tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("pipeline")
    env = os.environ | {
        "SILVER_CATALOG": "local",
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


SITES = {s.get("supplier_id") or s["plant_id"]: s for s in seed("plants") + seed("suppliers")}
SPEND = {s["supplier_id"]: int(s["annual_spend_usd_synthetic"]) for s in seed("suppliers")}


def happened_at(quake: dict) -> datetime:
    return datetime.fromtimestamp(quake["properties"]["time"] / 1000, tz=UTC)


def monday(quake: dict) -> date:
    day = happened_at(quake).date()
    return day - timedelta(days=day.weekday())


def radius_km(quake: dict) -> int:
    magnitude = quake["properties"]["mag"]
    return 600 if magnitude >= 6.5 else 300 if magnitude >= 5.5 else 100


def chord_km(quake: dict, site: dict) -> float:
    """Distance from the straight line through the earth, not the haversine formula used in dbt."""

    def on_sphere(lat, lon):
        lat, lon = math.radians(float(lat)), math.radians(float(lon))
        return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)

    lon, lat, _ = quake["geometry"]["coordinates"]
    chord = math.dist(on_sphere(lat, lon), on_sphere(site["latitude"], site["longitude"]))
    return 2 * 6371.0088 * math.asin(chord / 2)


def exposure(quakes: list[dict]) -> dict[str, list[tuple[float, float]]]:
    """Distance and magnitude of every quake in range, for each site that has one."""
    hits = {
        site_id: [(km, q["properties"]["mag"]) for q in quakes if (km := chord_km(q, site)) <= radius_km(q)]
        for site_id, site in SITES.items()
    }
    return {site_id: found for site_id, found in hits.items() if found}


def test_exposed_sites_match_the_independent_calculation(dashboard):
    expected = exposure(FEED)
    actual = {s["site_id"]: s for s in dashboard["sites"] if s["exposed"]}
    assert actual.keys() == expected.keys() == {"SUP-034"}
    for site_id, hits in expected.items():
        assert actual[site_id]["quake_count"] == len(hits)
        assert actual[site_id]["max_magnitude"] == max(magnitude for _, magnitude in hits)
        assert actual[site_id]["min_distance_km"] == pytest.approx(min(hits)[0], abs=0.06)


def test_headline_numbers_cover_the_past_7_days_only(dashboard):
    assert dashboard["kpis"] == {
        "quakes": len(FEED),
        "plants_exposed": 0,
        "plants_total": 10,
        "suppliers_exposed": 1,
        "suppliers_total": 48,
        "spend_exposed_usd_synthetic": SPEND["SUP-034"],
        "spend_total_usd_synthetic": sum(SPEND.values()),
    }
    assert dashboard["as_of_utc"] == FETCHED_AT.strftime("%Y-%m-%dT%H:%M:%SZ")


def nearest(quake: dict) -> dict:
    """What the page says about a quake and the site nearest to it."""
    km, site_id = min((chord_km(quake, site), site_id) for site_id, site in SITES.items())
    return {
        "event_id": quake["id"],
        "time_utc": happened_at(quake).replace(tzinfo=None).isoformat() + "Z",
        "magnitude": quake["properties"]["mag"],
        "place": quake["properties"]["place"],
        "url": quake["properties"]["url"],
        "radius_km": radius_km(quake),
        "site_id": site_id,
        "distance_km": pytest.approx(km, abs=0.06),
    }


def test_the_closest_quake_and_the_last_exposure_match_the_independent_calculation(dashboard):
    closest = min((nearest(quake) for quake in FEED), key=lambda n: n["distance_km"].expected)
    assert dashboard["closest_quake"] == closest
    last = max((quake for quake in OLDER + FEED if exposure([quake])), key=happened_at)
    assert dashboard["last_exposure"] == nearest(last)


def test_quiet_weeks_count_whole_weeks_only(dashboard):
    # Five weeks have data. The first may have started before the data did, and the last is not over.
    middle = [week["week_start"] for week in dashboard["weekly"]][1:-1]
    exposed = {monday(quake).isoformat() for quake in OLDER + FEED if exposure([quake])}
    assert dashboard["history"] == {
        "first_week": middle[0],
        "weeks": len(middle),
        "quiet_weeks": len(set(middle) - exposed),
    }


def test_every_quake_on_the_page_matches_the_raw_feed(dashboard):
    expected = {
        quake["id"]: {
            "event_id": quake["id"],
            "time_utc": happened_at(quake).replace(tzinfo=None).isoformat() + "Z",
            "magnitude": quake["properties"]["mag"],
            "depth_km": quake["geometry"]["coordinates"][2],
            "latitude": quake["geometry"]["coordinates"][1],
            "longitude": quake["geometry"]["coordinates"][0],
            "place": quake["properties"]["place"],
            "url": quake["properties"]["url"],
            "radius_km": radius_km(quake),
            "sites_exposed": len(exposure([quake])),
        }
        for quake in FEED
    }
    assert {quake["event_id"]: quake for quake in dashboard["quakes"]} == expected


def test_every_site_on_the_page_matches_the_csv_files(dashboard):
    assert {s["site_id"] for s in dashboard["sites"]} == SITES.keys()
    for site in dashboard["sites"]:
        row = SITES[site["site_id"]]
        assert (site["name"], site["city"], site["country"]) == (row["name"], row["city"], row["country"])
        assert (site["latitude"], site["longitude"]) == (float(row["latitude"]), float(row["longitude"]))
        assert site["spend_usd_synthetic"] == SPEND.get(site["site_id"])
        if not site["exposed"]:
            assert (site["quake_count"], site["max_magnitude"], site["min_distance_km"]) == (0, None, None)


def test_weekly_history_matches_the_independent_calculation(dashboard):
    weeks: dict[str, list[dict]] = {}
    for quake in OLDER + FEED:
        weeks.setdefault(monday(quake).isoformat(), []).append(quake)
    expected = []
    for week_start, quakes in sorted(weeks.items()):
        suppliers = exposure(quakes).keys() & SPEND.keys()
        expected.append(
            {
                "week_start": week_start,
                "quakes": len(quakes),
                "suppliers_exposed": len(suppliers),
                "spend_exposed_usd_synthetic": sum(SPEND[s] for s in suppliers),
                "in_progress": week_start == "2026-12-21",
            }
        )
    assert dashboard["weekly"] == expected
    exposed = {week["week_start"]: week["spend_exposed_usd_synthetic"] for week in expected}
    assert exposed["2026-11-23"] == SPEND["SUP-011"]  # once, although two quakes were near
    assert exposed["2026-11-30"] == 0  # a plant has no spend


def test_the_page_says_how_much_data_it_was_made_from(dashboard):
    files = sorted((RAW / "usgs").rglob("*.json"))
    pipeline = dashboard["pipeline"]
    assert dashboard["window_days"] == 7
    assert pipeline["silver_rows"] == len({quake["id"] for quake in OLDER + FEED})
    assert (pipeline["raw_files"], pipeline["raw_bytes_latest"]) == (len(files), files[-1].stat().st_size)


def test_every_dbt_test_passed(dashboard):
    dbt = dashboard["pipeline"]["dbt"]
    assert dbt["tests_passed"] == dbt["tests_total"] > 0
    assert dbt["models_built"] == 7
    # To every site in range, or else to the nearest one. The first run calculates them all.
    distances = sum(len(exposure([quake])) or 1 for quake in OLDER + FEED)
    assert dbt["distances_calculated"] == dashboard["pipeline"]["distances"] == distances
