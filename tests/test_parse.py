import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ingest.parse import from_epoch_ms, parse

FIXTURE = Path(__file__).parent / "fixtures" / "usgs_sample_20261225.json"
PATH = "data/raw/usgs/dt=2026-12-25/223015.json"


@pytest.fixture
def feed() -> dict:
    return json.loads(FIXTURE.read_text())


def rows_by_id(feed: dict) -> dict:
    return {r["event_id"]: r for r in parse(json.dumps(feed), PATH).rows}


def test_epoch_milliseconds_become_utc():
    # `date -u -r 1797728418` prints 2026-12-20 01:00:18
    assert from_epoch_ms(1797728418662) == datetime(2026, 12, 20, 1, 0, 18, 662000, tzinfo=UTC)


def test_coordinates_are_lon_lat_depth(feed):
    row = rows_by_id(feed)["us7000u8jv"]  # 199 km N of Palu, Indonesia: just north of the equator
    assert (row["latitude"], row["longitude"], row["depth_km"]) == (0.8933, 119.93, 35.0)


def test_missing_magnitude_is_skipped_and_counted(feed):
    feed["features"][0]["properties"]["mag"] = None
    snapshot = parse(json.dumps(feed), PATH)
    assert len(snapshot.rows) == 4
    assert snapshot.skipped == {"not_an_earthquake": 0, "no_magnitude": 1}


def test_non_earthquakes_are_skipped_and_counted(feed):
    feed["features"][0]["properties"]["type"] = "quarry blast"
    snapshot = parse(json.dumps(feed), PATH)
    assert len(snapshot.rows) == 4
    assert snapshot.skipped == {"not_an_earthquake": 1, "no_magnitude": 0}


@pytest.mark.parametrize("newest_first", [True, False])
def test_duplicate_event_keeps_latest_update(feed, newest_first):
    revised = copy.deepcopy(feed["features"][0])
    revised["properties"]["mag"] = 5.9
    revised["properties"]["updated"] += 1
    feed["features"].insert(0 if newest_first else len(feed["features"]), revised)
    rows = parse(json.dumps(feed), PATH).rows
    assert len(rows) == 5
    assert rows_by_id(feed)[revised["id"]]["magnitude"] == 5.9


def test_ingest_time_comes_from_the_file_name(feed):
    snapshot = parse(json.dumps(feed), PATH)
    assert snapshot.ingested_at == datetime(2026, 12, 25, 22, 30, 15, tzinfo=UTC)
    assert {r["source_file"] for r in snapshot.rows} == {"dt=2026-12-25/223015.json"}


def test_path_that_is_not_a_raw_file_is_refused(feed):
    with pytest.raises(ValueError, match="not a raw feed path"):
        parse(json.dumps(feed), "somewhere/else.json")
