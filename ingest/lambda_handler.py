"""The daily fetch as an AWS Lambda function: one USGS snapshot into the bronze prefix of the bucket."""

import os
from datetime import UTC, datetime

import boto3  # part of the Lambda runtime, so it is not in the zip

from ingest.fetch import FEED_URL, check_complete, get, raw_path
from ingest.log import log


def handler(event: dict, context: object) -> dict:
    fetched_at = datetime.now(UTC)
    body = get(FEED_URL)
    events = check_complete(body)
    key = raw_path("raw", fetched_at)
    # IfNoneMatch: fail instead of overwriting a file from the same second
    boto3.client("s3").put_object(Bucket=os.environ["BUCKET"], Key=key, Body=body, IfNoneMatch="*")
    log("fetched", key=key, events=events, bytes=len(body))
    return {"key": key, "events": events}
