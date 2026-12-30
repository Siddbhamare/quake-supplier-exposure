"""Write the gold tables as the one JSON file the static dashboard reads. SPEC.md has the contract."""

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import fsspec

from ingest.fetch import raw_root
from ingest.log import RUN_ID, log
from silver.load import raw_files

AS_OF = "select max(ingested_at_utc) as as_of_utc from gold.dim_earthquakes"

QUAKES = f"""
    select
        event_id, event_time_utc as time_utc, magnitude, depth_km, latitude, longitude,
        coalesce(place, 'Unnamed location') as place, event_url as url, exposure_radius_km as radius_km,
        (select count(*) from gold.fct_site_quake_exposure as f where f.event_id = q.event_id)
            as sites_exposed
    from gold.dim_earthquakes as q
    where event_time_utc > ({AS_OF}) - interval 7 day
    order by magnitude desc, event_time_utc desc
"""  # noqa: S608

SITES = """
    with sites as (
        select plant_id as site_id, 'plant' as site_type, name, city, country, latitude, longitude, plant_id,
            null as spend_usd_synthetic
        from gold.plants
        union all
        select supplier_id, 'supplier', name, city, country, latitude, longitude, plant_id,
            annual_spend_usd_synthetic
        from gold.suppliers
    )
    select
        sites.*, hit.site_id is not null as exposed, coalesce(hit.quake_count, 0) as quake_count,
        hit.max_magnitude, hit.min_distance_km, hit.nearest_event_id
    from sites
    left join gold.mart_last_7_days_exposure as hit on hit.site_id = sites.site_id
    order by exposed desc, spend_usd_synthetic desc nulls last, sites.site_id
"""

DISTANCES = """
    select
        q.event_id, q.event_time_utc as time_utc, q.magnitude, coalesce(q.place, 'Unnamed location') as place,
        q.event_url as url, q.exposure_radius_km as radius_km, d.site_id, d.distance_km
    from gold.fct_quake_site_distance as d
    inner join gold.dim_earthquakes as q on q.event_id = d.event_id
"""

# In a quiet week these two are the news: how close it came, and when it last happened.
CLOSEST_QUAKE = f"""
    {DISTANCES}
    where q.event_time_utc > ({AS_OF}) - interval 7 day
    order by d.distance_km, d.site_id
    limit 1
"""

LAST_EXPOSURE = f"{DISTANCES} where d.inside_radius order by time_utc desc, d.distance_km, d.site_id limit 1"

WEEKLY = f"""
    with quakes as (
        select week_start, count(*) as quakes from gold.dim_earthquakes group by week_start
    ),
    exposed as (
        select week_start, count(*) as suppliers, sum(spend_exposed_usd_synthetic) as spend
        from gold.mart_weekly_supplier_exposure
        group by week_start
    )
    select
        week_start, quakes, coalesce(suppliers, 0) as suppliers_exposed,
        cast(coalesce(spend, 0) as bigint) as spend_exposed_usd_synthetic,
        week_start = cast(date_trunc('week', ({AS_OF})) as date) as in_progress
    from quakes
    left join exposed using (week_start)
    where week_start > date_trunc('week', ({AS_OF})) - interval 52 week
    order by week_start
"""  # noqa: S608

# Whole weeks only: the first one may have begun before the data does, and the last one is not over.
HISTORY = f"""
    with weeks as (
        select q.week_start, count_if(d.inside_radius) as exposures
        from gold.dim_earthquakes as q
        inner join gold.fct_quake_site_distance as d on d.event_id = q.event_id
        group by q.week_start
    )
    select
        min(week_start) as first_week, count(*) as weeks, count_if(exposures = 0) as quiet_weeks
    from weeks
    where week_start > (select min(week_start) from weeks)
        and week_start < date_trunc('week', ({AS_OF}))
"""  # noqa: S608


def rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    cursor = con.execute(sql)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def kpis(quakes: list[dict], sites: list[dict]) -> dict:
    plants = [s for s in sites if s["site_type"] == "plant"]
    suppliers = [s for s in sites if s["site_type"] == "supplier"]
    exposed = [s for s in suppliers if s["exposed"]]
    return {
        "quakes": len(quakes),
        "plants_exposed": sum(s["exposed"] for s in plants),
        "plants_total": len(plants),
        "suppliers_exposed": len(exposed),
        "suppliers_total": len(suppliers),
        "spend_exposed_usd_synthetic": sum(s["spend_usd_synthetic"] for s in exposed),
        "spend_total_usd_synthetic": sum(s["spend_usd_synthetic"] for s in suppliers),
    }


def dbt_summary(target: Path) -> dict:
    """What `dbt build` reported."""
    report = json.loads((target / "run_results.json").read_text())
    kinds = [(r["unique_id"].split(".")[0], r["status"]) for r in report["results"]]
    tests = [status for kind, status in kinds if kind in ("test", "unit_test")]
    distances = next(r for r in report["results"] if r["unique_id"].endswith(".fct_quake_site_distance"))
    return {
        "tests_passed": tests.count("pass"),
        "tests_total": len(tests),
        "models_built": kinds.count(("model", "success")),
        "distances_calculated": distances["adapter_response"]["rows_affected"],
        "elapsed_s": round(report["elapsed_time"], 1),
    }


def to_json(value: datetime | date) -> str:
    """Gold timestamps carry no zone and mean UTC, so say so in the JSON."""
    return value.isoformat() + ("Z" if isinstance(value, datetime) else "")


def dashboard(con: duckdb.DuckDBPyConnection, target: Path, raw: str) -> dict:
    quakes, sites = rows(con, QUAKES), rows(con, SITES)
    files = raw_files(raw)
    newest = fsspec.url_to_fs(files[-1])
    return {
        "as_of_utc": rows(con, AS_OF)[0]["as_of_utc"],
        "window_days": 7,
        "kpis": kpis(quakes, sites),
        "closest_quake": rows(con, CLOSEST_QUAKE)[0],
        "last_exposure": next(iter(rows(con, LAST_EXPOSURE)), None),
        "history": rows(con, HISTORY)[0],
        "quakes": quakes,
        "sites": sites,
        "weekly": rows(con, WEEKLY),
        "pipeline": {
            "built_at_utc": datetime.now(UTC).replace(tzinfo=None, microsecond=0),
            "run_id": RUN_ID,
            "git_sha": os.environ.get("GITHUB_SHA", "local")[:7],
            "silver_rows": con.execute("select count(*) from gold.dim_earthquakes").fetchone()[0],
            "distances": con.execute("select count(*) from gold.fct_quake_site_distance").fetchone()[0],
            "raw_files": len(files),
            "raw_bytes_latest": newest[0].size(newest[1]),
            "dbt": dbt_summary(target),
        },
    }


def main() -> None:
    out = Path(os.environ.get("SITE_DATA", "site/data/dashboard.json"))
    target = Path(os.environ.get("DBT_TARGET_PATH", "dbt/target"))
    with duckdb.connect(os.environ.get("DUCKDB_PATH", "data/quake.duckdb"), read_only=True) as con:
        data = dashboard(con, target, raw_root())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, default=to_json, separators=(",", ":")))
    log("exported", path=str(out), bytes=out.stat().st_size, **data["kpis"])


if __name__ == "__main__":
    main()
