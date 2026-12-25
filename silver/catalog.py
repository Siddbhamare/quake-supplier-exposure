"""Open silver.earthquakes, locally (SQLite catalog, files on disk) or on AWS (Glue catalog, S3).

`python -m silver.catalog` prints the current Iceberg metadata file, which is what DuckDB reads.
"""

import os
from pathlib import Path

from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.types import DoubleType, IntegerType, NestedField, StringType, TimestampType

NAME = "silver.earthquakes"

# Timestamps are stored without a zone and always mean UTC, hence the _utc suffix. A zoned type
# would make date_trunc('week', ...) in DuckDB depend on the time zone of the machine.
SCHEMA = Schema(
    NestedField(1, "event_id", StringType(), required=True),
    NestedField(2, "event_time_utc", TimestampType(), required=True),
    NestedField(3, "updated_time_utc", TimestampType(), required=True),
    NestedField(4, "magnitude", DoubleType(), required=True),
    NestedField(5, "mag_type", StringType()),
    NestedField(6, "depth_km", DoubleType()),
    NestedField(7, "latitude", DoubleType(), required=True),
    NestedField(8, "longitude", DoubleType(), required=True),
    NestedField(9, "place", StringType()),
    NestedField(10, "status", StringType()),
    NestedField(11, "tsunami", IntegerType()),
    NestedField(12, "event_url", StringType()),
    NestedField(13, "ingested_at_utc", TimestampType(), required=True),
    NestedField(14, "source_file", StringType(), required=True),
    identifier_field_ids=[1],
)


def open_catalog() -> Catalog:
    if os.environ.get("SILVER_CATALOG", "local") == "glue":
        return load_catalog("glue", type="glue", warehouse=os.environ["ICEBERG_WAREHOUSE"])
    root = Path(os.environ.get("WAREHOUSE", "data/warehouse")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return load_catalog("local", type="sql", uri=f"sqlite:///{root}/catalog.db", warehouse=f"file://{root}")


def open_table() -> Table:
    catalog = open_catalog()
    if catalog.table_exists(NAME):  # create_table_if_not_exists leaves a stray metadata file on every call
        return catalog.load_table(NAME)
    if not catalog.namespace_exists("silver"):
        catalog.create_namespace("silver")
    return catalog.create_table(NAME, schema=SCHEMA, properties={"format-version": "2"})


if __name__ == "__main__":
    print(open_table().metadata_location)
