"""Fail the run when silver is empty or stale.

A row's ingest time only moves when USGS adds or revises the event, so this also catches a feed
that still answers HTTP 200 but has stopped updating.
"""

from datetime import UTC, datetime, timedelta

from ingest.log import log
from silver.catalog import open_table
from silver.load import read_rows

MAX_AGE = timedelta(hours=26)  # one daily run plus two hours of slack


class DataCheckError(RuntimeError):
    pass


def check(ingest_times: list[datetime], now: datetime) -> timedelta:
    """Return the age of the newest row, or raise."""
    if not ingest_times:
        raise DataCheckError("silver.earthquakes has 0 rows")
    age = now - max(ingest_times)
    if age > MAX_AGE:
        raise DataCheckError(f"the newest row was ingested {age} ago; the limit is {MAX_AGE}")
    return age


def main() -> None:
    ingest_times = [row["ingested_at_utc"] for row in read_rows(open_table()).values()]
    age = check(ingest_times, datetime.now(UTC))
    log("data_checks_passed", rows=len(ingest_times), age_hours=round(age.total_seconds() / 3600, 2))


if __name__ == "__main__":
    main()
