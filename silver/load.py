"""Merge raw USGS snapshots into silver.earthquakes. Safe to run twice on the same file."""

import argparse
import os

import fsspec
import pyarrow as pa
from pyiceberg.expressions import In
from pyiceberg.table import Table

from ingest.fetch import raw_root
from ingest.log import log
from ingest.parse import Snapshot, parse
from silver.catalog import SCHEMA, open_table

STORED = SCHEMA.as_arrow()
IN_MEMORY = pa.schema(
    [f.with_type(pa.timestamp("us", tz="UTC")) if pa.types.is_timestamp(f.type) else f for f in STORED]
)


def merge(current: dict[str, dict], snapshot: Snapshot) -> dict[str, dict]:
    """Apply one snapshot to the current rows, keyed by event_id.

    The latest USGS revision wins. A snapshot also lists every M4.5+ event between its oldest and
    newest event, so a row in that span that it does not list was withdrawn, renumbered or
    downgraded by USGS, and is dropped. A snapshot older than what is already loaded never drops rows.
    """
    merged = dict(current)
    for row in snapshot.rows:
        old = merged.get(row["event_id"])
        if old is None or row["updated_time_utc"] > old["updated_time_utc"]:
            merged[row["event_id"]] = row

    if all(snapshot.ingested_at >= row["ingested_at_utc"] for row in current.values()):
        listed = {row["event_id"] for row in snapshot.rows}
        times = [row["event_time_utc"] for row in snapshot.rows]
        oldest, newest = min(times), max(times)
        merged = {
            event_id: row
            for event_id, row in merged.items()
            if event_id in listed or not oldest <= row["event_time_utc"] <= newest
        }
    return merged


def read_rows(table: Table) -> dict[str, dict]:
    return {row["event_id"]: row for row in table.scan().to_arrow().cast(IN_MEMORY).to_pylist()}


def load(paths: list[str], table: Table) -> dict[str, int]:
    before = after = read_rows(table)
    for path in paths:
        with fsspec.open(path, "rb") as f:
            snapshot = parse(f.read(), path)
        after = merge(after, snapshot)
        log("parsed", path=path, rows=len(snapshot.rows), skipped=snapshot.skipped)

    changed = [row for event_id, row in after.items() if before.get(event_id) != row]
    dropped = [event_id for event_id in before if event_id not in after]
    with table.transaction() as transaction:
        if dropped:
            transaction.delete(In("event_id", dropped))
        if changed:
            transaction.upsert(pa.Table.from_pylist(changed, schema=IN_MEMORY).cast(STORED))
    return {"files": len(paths), "changed": len(changed), "dropped": len(dropped), "rows": len(after)}


def raw_files(root: str) -> list[str]:
    """Every raw file, oldest first. The path starts with the fetch time, so sorting by name is enough."""
    fs, base = fsspec.url_to_fs(root)
    return [fs.unstrip_protocol(p) for p in sorted(fs.glob(f"{base}/usgs/dt=*/*.json"))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="replay every raw file instead of only the newest")
    args = parser.parse_args()

    files = raw_files(raw_root())
    if not files:
        raise SystemExit(f"no raw files under {raw_root()}; run `python -m ingest.fetch` first")
    table = open_table()
    result = load(files if args.all else files[-1:], table)
    log("loaded_silver", catalog=os.environ.get("SILVER_CATALOG", "local"), **result)


if __name__ == "__main__":
    main()
