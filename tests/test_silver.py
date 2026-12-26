import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from silver.catalog import SCHEMA, open_table
from silver.load import load, raw_files, read_rows

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "usgs_sample_20261225.json").read_text())
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@pytest.fixture
def table(tmp_path, monkeypatch):
    monkeypatch.setenv("SILVER_CATALOG", "local")  # never the real table, even if the AWS variables are set
    monkeypatch.setenv("WAREHOUSE", str(tmp_path / "warehouse"))
    return open_table()


@pytest.fixture
def raw(tmp_path):
    """Write a snapshot the way ingest.fetch does and return its path."""

    def write(features: list[dict], day: int = 25) -> str:
        path = tmp_path / "raw" / "usgs" / f"dt=2026-12-{day}" / "060000.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"features": features}))
        return str(path)

    return write


def event(event_id: str, day: int, magnitude: float = 5.0, updated: int = 0) -> dict:
    """An M4.5+ event at noon on a day in December 2026; `updated` counts hours after the event."""
    time = datetime(2026, 12, day, 12, tzinfo=UTC)
    feature = json.loads(json.dumps(FIXTURE["features"][0]))
    feature["id"] = event_id
    feature["properties"] |= {
        "mag": magnitude,
        "time": (time - EPOCH) // timedelta(milliseconds=1),
        "updated": (time + timedelta(hours=updated) - EPOCH) // timedelta(milliseconds=1),
    }
    return feature


def magnitudes(table) -> dict[str, float]:
    return {event_id: row["magnitude"] for event_id, row in read_rows(table).items()}


def test_schema_and_format_version_match_the_spec(table):
    assert table.format_version == 2
    assert table.schema().as_struct() == SCHEMA.as_struct()
    assert table.schema().identifier_field_names() == {"event_id"}


def test_real_feed_survives_the_round_trip(table, raw):
    load([raw(FIXTURE["features"])], table)
    row = read_rows(table)["us7000u8jv"]
    assert row["event_time_utc"] == datetime(2026, 12, 25, 21, 52, 23, 612000, tzinfo=UTC)
    assert (row["magnitude"], row["latitude"], row["longitude"]) == (5.5, 0.8933, 119.93)


def test_loading_the_same_file_twice_changes_nothing(table, raw):
    path = raw(FIXTURE["features"])
    load([path], table)
    rows, snapshots = read_rows(table), len(table.snapshots())
    assert load([path], table) == {"files": 1, "changed": 0, "dropped": 0, "rows": 5}
    assert read_rows(table) == rows
    assert len(table.snapshots()) == snapshots


def test_revised_event_replaces_the_old_row(table, raw):
    first = raw([event("a", 20), event("b", 21)])
    load([first], table)
    second = raw([event("a", 20, magnitude=5.6, updated=5), event("b", 21)], day=26)
    # b keeps its first ingest time. If it moved, the 26-hour check would miss a feed that has frozen.
    assert load([first, second], table) == {"files": 2, "changed": 1, "dropped": 0, "rows": 2}
    assert magnitudes(table) == {"a": 5.6, "b": 5.0}


def test_older_revision_arriving_late_is_ignored(table, raw):
    newer = raw([event("a", 20, magnitude=5.6, updated=5)], day=25)
    older = raw([event("a", 20, magnitude=5.0, updated=1)], day=26)
    load([newer, older], table)
    assert magnitudes(table) == {"a": 5.6}


def test_event_withdrawn_by_usgs_leaves_silver(table, raw):
    first = raw([event("a", 20), event("gone", 21), event("c", 22)])
    load([first], table)
    second = raw([event("a", 20), event("c", 22)], day=26)
    assert load([first, second], table) == {"files": 2, "changed": 0, "dropped": 1, "rows": 2}
    assert set(magnitudes(table)) == {"a", "c"}


def test_events_that_only_aged_out_of_the_feed_stay(table, raw):
    load(
        [raw([event("last_week", 14), event("a", 20)]), raw([event("a", 20), event("b", 24)], day=26)], table
    )
    assert set(magnitudes(table)) == {"last_week", "a", "b"}


def test_a_run_a_day_gives_the_same_table_as_a_rebuild(table, raw, tmp_path):
    raw([event("a", 9), event("gone", 10), event("b", 11)], day=11)
    raw([event("a", 9), event("b", 11, magnitude=5.2, updated=20)], day=12)
    raw([event("c", 18), event("d", 19)], day=20)  # too late to notice that `gone` is missing
    files = raw_files(str(tmp_path / "raw"))
    assert [f[-22:] for f in files] == [f"2026-12-{d}/060000.json" for d in (11, 12, 20)]
    for days in (1, 2, 3, 3):
        load(files[:days], table)
    day_by_day = read_rows(table)
    assert magnitudes(table) == {"a": 5.0, "b": 5.2, "c": 5.0, "d": 5.0}

    table.delete()
    load(files, table)
    assert read_rows(table) == day_by_day
    load(files[:1], table)
    assert set(magnitudes(table)) == {"a", "gone", "b"}
