"""The timing table in the README: the SQL of fct_quake_site_distance with more and more sites.

Run it by hand, after `make history` and `make run-local`.
    uv run python scripts/time_distances.py
"""

import os
import re
import time
from pathlib import Path

import duckdb

MODEL = "compiled/quake_exposure/models/marts/fct_quake_site_distance.sql"
FILTER = "where comparison_key not in (select comparison_key from done)"


def main() -> None:
    sql = (Path(os.environ.get("DBT_TARGET_PATH", "dbt/target")) / MODEL).read_text()
    sql = re.sub(r"where comparison_key not in \(.*?\)", "", sql)  # it is only there after a second run
    sql = re.sub(r'"\w+"\."gold"\."stg_sites"', "sites", sql)
    first_run = re.sub(r'"\w+"\."gold"\."dim_earthquakes"', "quakes", sql)
    usual_run = re.sub(r'"\w+"\."gold"\."dim_earthquakes"', f"(select * from quakes {FILTER})", sql)  # noqa: S608

    con = duckdb.connect()
    con.execute("set temp_directory = ''")  # rather fail than fill the disk
    con.execute(f"attach '{os.environ.get('DUCKDB_PATH', 'data/quake.duckdb')}' as db (read_only)")
    con.execute("create table quakes as select * from db.gold.dim_earthquakes")
    con.execute("create table done as select * from quakes order by event_time_utc desc offset 20")
    con.execute("select setseed(0.5)")
    for sites in (58, 1_000, 10_000):
        con.execute(
            "create or replace table sites as select site_id, latitude, longitude from db.gold.stg_sites"
        )
        extra = "select 'R' || range, random() * 140 - 60, random() * 360 - 180 from range(?)"
        con.execute(f"insert into sites {extra}", [sites - 58])
        for name, query in (("all quakes", first_run), ("20 new quakes", usual_run)):
            start = time.perf_counter()
            con.execute(
                f"create or replace table result as {query}"
            )  # written out, or DuckDB skips the distances
            seconds = time.perf_counter() - start
            print(f"{sites:>6,} sites  {name:<13}  {seconds:7.3f} s", flush=True)


if __name__ == "__main__":
    main()
