"""The timing table in the README: the SQL of fct_quake_site_distance with more and more sites.

Run it by hand, after `make history` and `make run-local`. The last line takes more than a minute.
    uv run python scripts/time_distances.py
"""

import os
import re
import time
from pathlib import Path

import duckdb

MODEL = "compiled/quake_exposure/models/marts/fct_quake_site_distance.sql"


def main() -> None:
    sql = (Path(os.environ.get("DBT_TARGET_PATH", "dbt/target")) / MODEL).read_text()
    # The same SQL on small tables of our own. `done` is empty, so nothing counts as compared already.
    for table, ours in {
        "dim_earthquakes": "quakes",
        "stg_sites": "sites",
        "fct_quake_site_distance": "done",
    }.items():
        sql = re.sub(rf'"\w+"\."gold"\."{table}"', ours, sql)

    con = duckdb.connect()
    con.execute("set temp_directory = ''")  # rather fail than fill the disk
    con.execute(f"attach '{os.environ.get('DUCKDB_PATH', 'data/quake.duckdb')}' as db (read_only)")
    con.execute("create table done (comparison_key varchar)")
    con.execute("select setseed(0.5)")
    for sites in (58, 1_000, 10_000):
        con.execute(
            "create or replace table sites as select site_id, latitude, longitude from db.gold.stg_sites"
        )
        extra = "select 'R' || range, random() * 140 - 60, random() * 360 - 180 from range(?)"
        con.execute(f"insert into sites {extra}", [sites - 58])
        for limit in ("limit 20", ""):
            newest = f"select * from db.gold.dim_earthquakes order by event_time_utc desc {limit}"  # noqa: S608
            con.execute(f"create or replace table quakes as {newest}")
            start = time.perf_counter()
            con.execute(
                f"create or replace table result as {sql}"
            )  # written out, or DuckDB skips the distances
            seconds = time.perf_counter() - start
            count = con.execute("select count(*) from quakes").fetchone()[0]
            print(f"{sites:>6,} sites  {count:>8,} quakes  {seconds:8.3f} s", flush=True)


if __name__ == "__main__":
    main()
