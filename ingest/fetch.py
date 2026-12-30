"""Fetch a USGS earthquake snapshot and store the response body unchanged (bronze)."""

import argparse
import json
import os
from datetime import UTC, date, datetime, timedelta

import fsspec
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from ingest.log import log

FEED_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson"
FDSN_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"


class BadFeedError(RuntimeError):
    """USGS answered HTTP 200, but the body cannot be trusted. Nothing is saved, so existing data stays."""


def raw_root() -> str:
    return os.environ.get("RAW_ROOT", "data/raw")


def get(url: str, params: dict | None = None, backoff: float = 1.0) -> bytes:
    """GET with a 10 s timeout and 3 retries. Raises on anything but HTTP 200."""
    retry = Retry(total=3, backoff_factor=backoff, status_forcelist=[429, 500, 502, 503, 504])
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.mount("http://", HTTPAdapter(max_retries=retry))
        response = session.get(url, params=params, timeout=10)
    if response.status_code != 200:
        raise requests.HTTPError(f"HTTP {response.status_code} from {url}", response=response)
    return response.content


def check_complete(body: bytes) -> int:
    """Return the event count, or raise if the feed is empty or shorter than it says it is.

    A week without an M4.5+ quake does not happen. A short feed would make the silver merge drop
    good rows, because it treats a missing event as withdrawn.
    """
    feed = json.loads(body)
    listed, announced = len(feed["features"]), feed["metadata"]["count"]
    if listed == 0:
        raise BadFeedError("the feed contains zero events")
    if listed != announced:
        raise BadFeedError(f"the feed announces {announced} events but lists {listed}")
    return listed


def raw_path(root: str, fetched_at: datetime) -> str:
    return f"{root.rstrip('/')}/usgs/dt={fetched_at:%Y-%m-%d}/{fetched_at:%H%M%S}.json"


def save(body: bytes, root: str, fetched_at: datetime) -> str:
    """Write a new file. Mode "x" never overwrites: a second fetch in the same second takes the next one."""
    path = raw_path(root, fetched_at)
    try:
        with fsspec.open(path, "xb", auto_mkdir=True) as f:
            f.write(body)
    except FileExistsError:
        return save(body, root, fetched_at + timedelta(seconds=1))
    return path


def since(start: date) -> dict:
    # The M4.5+ feed goes by magnitude rounded to one decimal, so it starts at 4.45
    return {"format": "geojson", "minmagnitude": 4.45, "starttime": start.isoformat()}


def backfill_params(weeks: int, today: date) -> dict:
    """Start on a Monday so the first week in the history is a whole one."""
    monday = today - timedelta(days=today.weekday())
    return since(monday - timedelta(weeks=weeks))


def year_params(year: int) -> dict:
    """USGS refuses more than 20,000 events at once. No year since 2006 has even half of that.

    A day of the year before is in it too, so that there is no gap between two files.
    """
    return since(date(year - 1, 12, 31)) | {"endtime": f"{year + 1}-01-01"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backfill-weeks", type=int, help="use the FDSN API for this many past weeks")
    parser.add_argument("--history-from", type=int, help="use the FDSN API for every year since this one")
    args = parser.parse_args()

    today = datetime.now(UTC).date()
    if args.history_from:
        wanted = [(FDSN_URL, year_params(year)) for year in range(args.history_from, today.year + 1)]
    elif args.backfill_weeks:
        wanted = [(FDSN_URL, backfill_params(args.backfill_weeks, today))]
    else:
        wanted = [(FEED_URL, None)]

    for url, params in wanted:
        fetched_at = datetime.now(UTC)
        body = get(url, params)
        events = check_complete(body)
        path = save(body, raw_root(), fetched_at)
        log("fetched", path=path, events=events, bytes=len(body))
        print(path)


if __name__ == "__main__":
    main()
