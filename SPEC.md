# SPEC: quake-supplier-exposure

## Business question
Which plants and tier-1 suppliers were within an exposure radius of an M4.5+ earthquake in the past 7 days, and how much (synthetic) annual spend is exposed?

## Sources
| Source | Use | Link |
|---|---|---|
| USGS real-time feed `4.5_week.geojson` | Daily load. Every fetch is a full snapshot of the past 7 days | https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php |
| USGS FDSN event API | Backfill of 10 weeks: for the first run, after a break of more than 7 days, and every Monday for quakes that USGS added late. Once, by hand: every year since 2006, one request each, because USGS refuses more than 20,000 events at once | https://earthquake.usgs.gov/fdsnws/event/1/ |
| `dbt/seeds/plants.csv`, `dbt/seeds/suppliers.csv` | Fictional manufacturer. Real city coordinates, invented names, invented spend | this repo |

Credit line: "Earthquake data courtesy of the U.S. Geological Survey". USGS data is in the public domain.

## Exposure rule (a project assumption, not a standard)
| Magnitude | Radius | `exposure_band` |
|---|---|---|
| 4.5 up to, not including, 5.5 | 100 km | `within_100km` |
| 5.5 up to, not including, 6.5 | 300 km | `within_300km` |
| 6.5 and above | 600 km | `within_600km` |

Magnitudes count as USGS shows them, rounded to one decimal. Its M4.5+ feed therefore starts at 4.45, and 5.45 gets the 300 km radius.

Distance is great-circle (haversine) with earth radius 6371.0088 km, from the epicentre to the site. Depth, soil and building strength are ignored.

A supplier counts as exposed when its own site is inside a radius. Its full annual spend is then counted once per period, however many quakes hit it.

## Layers and schemas

**Bronze** `raw/usgs/dt=YYYY-MM-DD/HHMMSS.json`: the response body exactly as received, stamped with the UTC fetch time. Never edited or overwritten. Silver can always be rebuilt from it.

**Silver** Iceberg table `silver.earthquakes`, format version 2, one row per event:

| Column | Type | Note |
|---|---|---|
| event_id | string | key |
| event_time_utc | timestamp | from epoch milliseconds |
| updated_time_utc | timestamp | latest wins |
| magnitude | double | |
| mag_type | string | |
| depth_km | double | |
| latitude, longitude | double | GeoJSON order is lon, lat, depth |
| place, status | string | |
| tsunami | int | |
| event_url | string | |
| ingested_at_utc | timestamp | fetch time taken from the raw file name, so rebuilds are repeatable |
| source_file | string | |

**Gold** (dbt):

| Model | Grain | Columns |
|---|---|---|
| `dim_earthquakes` | event | event_id, event_time_utc, week_start, magnitude, mag_type, depth_km, latitude, longitude, place, status, event_url, exposure_radius_km, ingested_at_utc, comparison_key |
| `fct_quake_site_distance` | event x site: every site inside the radius, and always the nearest one | event_id, site_id, distance_km, inside_radius, comparison_key |
| `fct_site_quake_exposure` | event x site, only pairs inside the radius | event_id, site_id, site_type, distance_km, magnitude, exposure_band, event_time_utc |
| `mart_weekly_supplier_exposure` | ISO week x supplier, only exposed suppliers | week_start, supplier_id, plant_id, max_magnitude, min_distance_km, spend_exposed_usd_synthetic |
| `mart_last_7_days_exposure` | site, only exposed sites | site_id, site_type, quake_count, max_magnitude, min_distance_km, nearest_event_id, spend_exposed_usd_synthetic |

`mart_last_7_days_exposure` answers the business question. "Past 7 days" ends at the newest `ingested_at_utc` in silver, not at the clock time of the query, so the same data always gives the same answer.

`fct_quake_site_distance` is the only incremental model, because comparing every quake with every site is the only step that grows with both. `comparison_key` holds everything a quake's distances depend on: its place, its radius, and a fingerprint of the distance formula, the site lists, and the SQL that reads and compares them. A run compares the quakes whose key is new, and deletes the rows whose key no quake has any more.

Three additions to the original plan: `fct_quake_site_distance`, `dim_earthquakes` (without it nobody can count quakes that hit nothing) and `mart_last_7_days_exposure` (a Monday-based weekly mart cannot answer a rolling 7-day question).

**Published file** `site/data/dashboard.json`, the only data the dashboard reads, besides the land outline in `site/land.txt`:

| Key | Content |
|---|---|
| `as_of_utc`, `window_days` | end and length of the window |
| `kpis` | quakes, plants_exposed, plants_total, suppliers_exposed, suppliers_total, spend_exposed_usd_synthetic, spend_total_usd_synthetic |
| `closest_quake` | the quake of the window nearest to any site: event_id, time_utc, magnitude, place, url, radius_km, site_id, distance_km |
| `last_exposure` | the newest quake with a site inside its radius, same keys, or null |
| `history` | first_week, weeks, quiet_weeks: whole weeks only, and how many of them had no exposed site |
| `quakes[]` | event_id, time_utc, magnitude, depth_km, latitude, longitude, place, url, radius_km, sites_exposed |
| `sites[]` | site_id, site_type, name, city, country, latitude, longitude, plant_id, spend_usd_synthetic, exposed, quake_count, max_magnitude, min_distance_km, nearest_event_id |
| `weekly[]` | the past 52 weeks: week_start, quakes, suppliers_exposed, spend_exposed_usd_synthetic, in_progress |
| `pipeline` | built_at_utc, run_id, git_sha, silver_rows, distances, raw_files, raw_bytes_latest, dbt {tests_passed, tests_total, models_built, distances_calculated, elapsed_s} |

The page never leads with a spend of $0. When only plants are exposed, it shows the distance to the nearest of their quakes. When nothing is, it shows `closest_quake`, `last_exposure` and `history`.

## Behaviour that tests must prove
1. Epoch milliseconds become UTC datetimes; coordinates are read as lon, lat, depth.
2. Loading the same raw files again changes nothing, and gives the same table as a rebuild from nothing.
3. A revised event replaces the old row; an older revision arriving late does not.
4. An event USGS withdraws, renumbers or downgrades below M4.5 leaves silver on the next load that covers its date.
5. HTTP 500 is retried three times, then the run fails. A feed with zero events, or with fewer events than its own header announces, fails too. None of them touches existing data.
6. Haversine is within 1% of the WGS84 geodesic (computed with GeographicLib 2.1) for three city pairs: Tokyo-Osaka 393.2 km, New York-London 5,585.2 km, Suva-Apia 1,151.1 km across the date line.
7. Magnitude band edges: 5.4 vs 5.5 and 6.4 vs 6.5 get different radii.
8. A supplier hit by several quakes in one week is counted once.
9. Data older than 26 hours, or an empty silver table, fails the run (`dbt source freshness`).
10. Runs that only calculate what changed end with the same gold tables as a rebuild from nothing. That holds when USGS revises, withdraws or adds a quake late, when a site moves, and after a fix in the loading code.

Pass threshold: every test green in CI.

## Where it runs
| Path | Bronze | Catalog | Warehouse | Orchestrator |
|---|---|---|---|---|
| Local | folder | SQLite | DuckDB | Airflow 3.4, `make run-local` or `docker compose up` |
| Public demo | `data` branch | SQLite, rebuilt each run | DuckDB, kept in the Actions cache | GitHub Actions, daily |
| AWS (written, not deployed) | S3, written by Lambda | Glue | Athena | EventBridge for the fetch, then by hand |

## Out of scope
Redshift, Glue jobs, MWAA, streaming, alerting, damage estimates, real supplier data, and forecasting.
