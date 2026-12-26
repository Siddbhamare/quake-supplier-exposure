"""The AWS paths, against a fake AWS on localhost. Nothing here needs an account."""

import json
import logging
import urllib.request
from datetime import datetime
from functools import partial
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError
from moto.server import ThreadedMotoServer
from pyiceberg.catalog import load_catalog

from ingest import lambda_handler
from ingest.fetch import BadFeedError
from silver.catalog import open_table
from silver.load import load, raw_files, read_rows

FEED = (Path(__file__).parent / "fixtures" / "usgs_sample_20261225.json").read_bytes()


@pytest.fixture
def aws(monkeypatch):
    """A fake AWS on localhost with one bucket, `lake`. Returns its S3 client.

    PyArrow talks to S3 from C++. It ignores moto's mock_aws() and AWS_ENDPOINT_URL, so without its own
    endpoint setting it would reach the real S3. Without a region it would ask the real S3 for one.
    """
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    url = "http://{}:{}".format(*server.get_host_and_port())
    for name, value in {
        "AWS_ENDPOINT_URL": url,
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_DEFAULT_REGION": "us-east-1",
    }.items():
        monkeypatch.setenv(name, value)
    fake_s3 = {"s3.endpoint": url, "s3.region": "us-east-1"}
    monkeypatch.setattr("silver.catalog.load_catalog", partial(load_catalog, **fake_s3))
    s3 = boto3.client("s3")
    s3.create_bucket(Bucket="lake")
    yield s3
    # moto keeps its state for the whole process, so clear it for the next test
    urllib.request.urlopen(urllib.request.Request(f"{url}/moto-api/reset", method="POST"))  # noqa: S310
    server.stop()


def test_lambda_writes_a_file_that_silver_loads_into_glue(aws, monkeypatch):
    monkeypatch.setenv("BUCKET", "lake")
    monkeypatch.setattr(lambda_handler, "get", lambda url: FEED)
    result = lambda_handler.handler({}, None)
    assert result["events"] == 5
    assert aws.get_object(Bucket="lake", Key=result["key"])["Body"].read() == FEED

    monkeypatch.setenv("SILVER_CATALOG", "glue")
    monkeypatch.setenv("ICEBERG_WAREHOUSE", "s3://lake/warehouse")
    files = raw_files("s3://lake/raw")
    assert files == [f"s3://lake/{result['key']}"]
    assert load(files, open_table()) == {"files": 1, "changed": 5, "dropped": 0, "rows": 5}

    table = open_table()
    assert table.metadata_location.startswith("s3://lake/warehouse/")
    assert set(read_rows(table)) == {f["id"] for f in json.loads(FEED)["features"]}
    assert load(files, table)["changed"] == 0


def test_lambda_does_not_overwrite_a_file_from_the_same_second(aws, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 12, 25, 6, tzinfo=tz)

    monkeypatch.setenv("BUCKET", "lake")
    monkeypatch.setattr(lambda_handler, "datetime", Clock)
    monkeypatch.setattr(lambda_handler, "get", lambda url: FEED)
    key = lambda_handler.handler({}, None)["key"]
    monkeypatch.setattr(lambda_handler, "get", lambda url: FEED + b" ")
    with pytest.raises(ClientError, match="PreconditionFailed"):
        lambda_handler.handler({}, None)
    assert aws.get_object(Bucket="lake", Key=key)["Body"].read() == FEED


def test_lambda_saves_nothing_when_the_feed_is_empty(aws, monkeypatch):
    monkeypatch.setenv("BUCKET", "lake")
    monkeypatch.setattr(lambda_handler, "get", lambda url: b'{"metadata": {"count": 0}, "features": []}')
    with pytest.raises(BadFeedError):
        lambda_handler.handler({}, None)
    assert aws.list_objects_v2(Bucket="lake")["KeyCount"] == 0
