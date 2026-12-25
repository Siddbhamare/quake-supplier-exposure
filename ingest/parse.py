"""Turn a raw USGS GeoJSON snapshot into typed rows for silver.earthquakes."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class Snapshot:
    """One raw file: its rows, when it was fetched, and what was left out and why."""

    rows: list[dict]
    ingested_at: datetime
    skipped: dict[str, int]


def from_epoch_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def fetched_at_from_path(path: str) -> datetime:
    """The raw file name is the only record of fetch time, so rebuilds give identical rows."""
    match = re.search(r"dt=(\d{4}-\d{2}-\d{2})/(\d{6})\.json$", path)
    if not match:
        raise ValueError(f"not a raw feed path: {path}")
    return datetime.strptime("".join(match.groups()), "%Y-%m-%d%H%M%S").replace(tzinfo=UTC)


def parse(body: bytes | str, path: str) -> Snapshot:
    ingested_at = fetched_at_from_path(path)
    source_file = path[path.index("dt=") :]
    skipped = {"not_an_earthquake": 0, "no_magnitude": 0}
    latest: dict[str, dict] = {}

    for feature in json.loads(body)["features"]:
        p = feature["properties"]
        if p["type"] != "earthquake":
            skipped["not_an_earthquake"] += 1
            continue
        if p["mag"] is None:
            skipped["no_magnitude"] += 1
            continue
        longitude, latitude, depth_km = feature["geometry"]["coordinates"]
        row = {
            "event_id": feature["id"],
            "event_time_utc": from_epoch_ms(p["time"]),
            "updated_time_utc": from_epoch_ms(p["updated"]),
            "magnitude": float(p["mag"]),
            "mag_type": p["magType"],
            "depth_km": None if depth_km is None else float(depth_km),
            "latitude": float(latitude),
            "longitude": float(longitude),
            "place": p["place"],
            "status": p["status"],
            "tsunami": p["tsunami"],
            "event_url": p["url"],
            "ingested_at_utc": ingested_at,
            "source_file": source_file,
        }
        seen = latest.get(row["event_id"])
        if seen is None or row["updated_time_utc"] > seen["updated_time_utc"]:
            latest[row["event_id"]] = row

    return Snapshot(rows=list(latest.values()), ingested_at=ingested_at, skipped=skipped)
