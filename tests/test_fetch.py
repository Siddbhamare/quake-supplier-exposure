"""Fetch is tested against a real local HTTP server, so the retry logic itself runs."""

import json
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
import requests

from ingest.fetch import BadFeedError, backfill_params, check_complete, get, main, raw_path, save, year_params
from silver.load import raw_files


@pytest.fixture
def usgs():
    """A stand-in for USGS that answers with the queued status codes, then 200."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            server.hits += 1
            status = server.statuses.pop(0) if server.statuses else 200
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b'{"features": [{}]}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.hits, server.statuses = 0, []
    server.url = f"http://127.0.0.1:{server.server_port}/"
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_recovers_after_two_http_500s(usgs):
    usgs.statuses = [500, 500]
    assert get(usgs.url, backoff=0) == b'{"features": [{}]}'
    assert usgs.hits == 3


def test_gives_up_after_three_retries(usgs):
    usgs.statuses = [500] * 10
    with pytest.raises(requests.RequestException):
        get(usgs.url, backoff=0)
    assert usgs.hits == 4  # the first try plus three retries


def test_http_404_fails_without_retrying(usgs):
    usgs.statuses = [404]
    with pytest.raises(requests.HTTPError):
        get(usgs.url, backoff=0)
    assert usgs.hits == 1


def feed(announced: int, listed: int) -> bytes:
    return json.dumps({"metadata": {"count": announced}, "features": [{}] * listed}).encode()


def test_complete_feed_passes():
    assert check_complete(feed(announced=3, listed=3)) == 3


def test_empty_feed_is_an_error():
    with pytest.raises(BadFeedError, match="zero events"):
        check_complete(feed(announced=0, listed=0))


def test_feed_shorter_than_it_announces_is_an_error():
    with pytest.raises(BadFeedError, match="announces 94 events but lists 40"):
        check_complete(feed(announced=94, listed=40))


def test_the_command_saves_nothing_from_a_short_feed(tmp_path, monkeypatch):
    monkeypatch.setenv("RAW_ROOT", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["fetch"])
    monkeypatch.setattr("ingest.fetch.get", lambda url, params: feed(announced=94, listed=40))
    with pytest.raises(BadFeedError):
        main()
    assert list(tmp_path.iterdir()) == []


def test_raw_file_is_byte_identical_and_partitioned_by_day(tmp_path):
    body = json.dumps({"features": [{}]}).encode()
    fetched_at = datetime(2026, 12, 25, 6, 5, 4, tzinfo=UTC)
    path = save(body, str(tmp_path), fetched_at)
    assert path == raw_path(str(tmp_path), fetched_at) == f"{tmp_path}/usgs/dt=2026-12-25/060504.json"
    assert open(path, "rb").read() == body


def test_two_fetches_in_the_same_second_keep_both_files(tmp_path):
    fetched_at = datetime(2026, 12, 25, 23, 59, 59, tzinfo=UTC)
    first = save(b"10 weeks", str(tmp_path), fetched_at)
    second = save(b"7 days", str(tmp_path), fetched_at)
    assert open(first, "rb").read() == b"10 weeks"
    assert open(second, "rb").read() == b"7 days"
    assert [f[-22:] for f in raw_files(str(tmp_path))] == ["2026-12-25/235959.json", "2026-12-26/000000.json"]


def test_backfill_starts_on_a_monday():
    # 2026-12-25 is a Friday, so its week began on Monday 2026-12-21; ten weeks earlier is 2026-10-12
    assert backfill_params(10, date(2026, 12, 25))["starttime"] == "2026-10-12"


def test_history_asks_for_one_year_at_a_time():
    # USGS refuses a request for more than 20,000 events. The busiest year since 2006 is 2011, with 9,586.
    # Each file starts a day early. One that begins at New Year is empty until the year's first quake, and
    # a withdrawn quake would stay if it lay between the last of one file and the first of the next.
    assert year_params(2011) == {
        "format": "geojson",
        "minmagnitude": 4.45,
        "starttime": "2010-12-31",
        "endtime": "2012-01-01",
    }


def test_the_history_command_saves_a_file_for_every_year(tmp_path, monkeypatch):
    asked = []

    def answer(url, params):
        asked.append(params["starttime"])
        return feed(announced=3, listed=3)

    this_year = datetime.now(UTC).year
    monkeypatch.setenv("RAW_ROOT", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["fetch", "--history-from", str(this_year - 2)])
    monkeypatch.setattr("ingest.fetch.get", answer)
    main()
    assert asked == [f"{year - 1}-12-31" for year in (this_year - 2, this_year - 1, this_year)]
    assert len(raw_files(str(tmp_path))) == 3
