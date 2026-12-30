import logging
import urllib.request
from functools import partial

import pytest


@pytest.fixture
def aws(monkeypatch):
    """A fake AWS on localhost with one bucket, `lake`. Returns its S3 client.

    PyArrow talks to S3 from C++. It ignores moto's mock_aws() and AWS_ENDPOINT_URL, so without its own
    endpoint setting it would reach the real S3. Without a region it would ask the real S3 for one.
    """
    import boto3  # here, because Airflow's virtualenv runs a test from this folder without these packages
    from moto.server import ThreadedMotoServer
    from pyiceberg.catalog import load_catalog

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
