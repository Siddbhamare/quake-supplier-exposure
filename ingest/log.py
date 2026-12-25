"""One JSON object per log line, tagged with the run it belongs to."""

import json
import os
import sys
import uuid
from datetime import UTC, datetime

RUN_ID = os.environ.get("RUN_ID") or uuid.uuid4().hex[:12]


def log(event: str, **fields) -> None:
    line = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "run_id": RUN_ID, "event": event}
    print(json.dumps(line | fields, default=str), file=sys.stderr, flush=True)
