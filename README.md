# Quake supplier exposure

[![ci](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/ci.yml/badge.svg)](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/ci.yml)
[![refresh](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/refresh.yml/badge.svg)](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/refresh.yml)

**[Live dashboard](https://siddbhamare.github.io/quake-supplier-exposure/)** · [dbt docs and lineage](https://siddbhamare.github.io/quake-supplier-exposure/dbt/index.html) · [Spec](SPEC.md)

When a strong earthquake hits, a purchasing team wants to know within the day which of its plants and tier-1 suppliers were close to it, and how much spend sits with them. This pipeline answers that question every day. It loads the public USGS earthquake feed, keeps one clean row per event in an Apache Iceberg table, compares new quakes with a supplier list in dbt, and publishes the answer as a page. The table goes back to 2006 and holds 155,618 earthquakes.

> **The company is invented.** Its 10 plants, 48 suppliers and all spend are synthetic, and every spend column says so in its name. The earthquakes are real.

<a href="https://siddbhamare.github.io/quake-supplier-exposure/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/dashboard-dark.png">
    <img alt="The dashboard on 25 December 2026: $4.7M of spend exposed, three totals, and a world map of quakes, plants and suppliers" src="docs/dashboard.png">
  </picture>
</a>

A second project, [quake-analyst-mcp](https://github.com/Siddbhamare/quake-analyst-mcp), lets Claude query a frozen copy of these tables in SQL.

## How it works

This is what runs today. GitHub Actions is the daily scheduler, so the demo costs nothing.

```mermaid
flowchart LR
    usgs[USGS feed<br>M4.5+, past 7 days] -->|fetch| raw[Bronze<br>raw JSON, never edited]
    history[USGS event API<br>every year since 2006] -->|once| raw
    raw -->|PyIceberg| silver[Silver<br>Iceberg table<br>one row per event]
    silver -->|dbt on DuckDB| gold[Gold<br>exposure marts]
    seeds[Plants and suppliers<br>synthetic CSV] --> gold
    gold -->|checks pass| page[Dashboard<br>GitHub Pages]
    gold -->|checks fail| stop[Run stops<br>yesterday's page stays]
    page ~~~ space[Room for the zoom buttons of GitHub]
    style space fill:none,stroke:none,color:transparent
```

On a laptop the same steps run in Docker, from `make`, or as an Airflow 3 DAG: `fetch >> load_silver >> dbt_build >> data_checks`.

The AWS version is written in Terraform. The Lambda function and the Iceberg load are tested against a local fake of AWS, and CI validates the Terraform files. **It has not been deployed.**

```mermaid
flowchart LR
    timer[EventBridge<br>Scheduler] --> fn[Lambda] --> s3[S3 bronze]
    usgs[USGS feed] --> fn
    s3 -->|PyIceberg| silver[Iceberg silver<br>Glue catalog, S3]
    silver -->|dbt-athena| gold[Iceberg gold] --> athena[Athena<br>100 MB limit per query]
    athena ~~~ space[Room for the zoom buttons of GitHub]
    style space fill:none,stroke:none,color:transparent
```

## Four things that would have made the answer wrong

- **Counting spend twice.** A supplier near three quakes appears three times in the join. In the week of 2 November 2026, summing over the join gives $54.5M. The right answer is $29.9M, because each supplier counts once a week.
- **Events that disappear.** USGS deletes events, merges them under a new id, or revises them below M4.5. They then vanish from the feed without a message. The load compares each snapshot with the table and drops the rows from the same days that USGS no longer lists.
- **A short answer that looks fine.** A feed cut off halfway would look like dozens of deletions. The fetch compares the event count in the feed's own header with the events listed, and saves nothing if they differ.
- **Quakes that are not quakes.** The feed also carries eruptions, landslides and explosions: 82 events since 2006, five of them North Korean nuclear tests. An [M4.9 landslide in Taiwan](https://earthquake.usgs.gov/earthquakes/eventpage/us6000qu4q) in July 2025 was 79 km from the Taichung plant and would have marked it as exposed.

## Comparing only what changed

To find the exposed sites, every quake is compared with every site. That is the one step that grows with both, so [its dbt model](dbt/models/marts/fct_quake_nearest_site.sql) is incremental: a run only takes the quakes that are new or that USGS revised. On most days that is about 20 of the 155,618.

| Sites | All quakes since 2006 | 20 quakes |
|---|---|---|
| 58, as here | 0.3 s | 0.002 s |
| 1,000 | 4.7 s | 0.002 s |
| 10,000 | 50 s | 0.002 s |

This is the query alone, measured with DuckDB on an Apple M3 Pro laptop, with random places for the 1,000 and 10,000 sites. With 58 sites it saves a fraction of a second. It starts to pay with a thousand.

The price is a table that can be wrong without any error: a revised quake could keep its old distance, and a withdrawn one could stay. So a quake is compared again when USGS revises it, and all of them are when a site, the radius rule or the distance formula changes. Withdrawn quakes are deleted in the same run. Every day a dbt test checks that the table holds exactly the current quakes. And [a pytest](tests/test_incremental.py) runs the pipeline day by day and once from nothing, and compares the tables.

## Run it locally

No accounts and no keys. The shortest way only needs Docker. It runs the pipeline on today's USGS data and serves the page on http://localhost:8000.

```bash
git clone https://github.com/Siddbhamare/quake-supplier-exposure && cd quake-supplier-exposure
docker compose up
```

`docker compose run --rm pipeline make history` adds every quake since 2006. It takes a minute, and once is enough.

Without Docker you need [uv](https://docs.astral.sh/uv/) and `make`, on macOS or Linux:

```bash
make setup
make history     # every quake since 2006: once, 107 MB
make run-local   # fetch, silver, dbt, checks, export, docs
make serve       # http://localhost:8000
```

`make run-local` only reads the 7-day feed. Run `make backfill` once a week, and after a break of more than 7 days: it reads the past 10 weeks again.

`make dag` runs the steps from fetch to data checks once through Airflow, and `make export` then updates the page. `make airflow` starts Airflow with its web page. Airflow gets a virtualenv of its own, because its constraints file rules out dbt-core.

## Tests

`make check` runs everything below, and so does CI on every pull request and every push to `main`.

| What | How many | Examples |
|---|---|---|
| pytest | 51 | An older revision that arrives late is ignored. HTTP 500 is retried three times. Data from a missed run stops the next steps. |
| dbt data tests | 47 | Keys are unique, coordinates are in range, a supplier appears once per week |
| dbt unit tests | 6 | Magnitude 5.4 and 5.5 get different radii |

Four tests carry most of the weight:

- The whole pipeline runs on three saved USGS files, and every number it publishes must match a calculation in plain Python that shares no code with it. That calculation even uses a different distance formula.
- A run a day, comparing only what changed, must end with the same tables as a rebuild from nothing.
- The distance macro must be within 1% of reference distances for three city pairs, one of them across the date line.
- The compiled dbt models must also parse as Athena SQL, although they are built on DuckDB.

## How it fails

| Problem | What happens |
|---|---|
| USGS answers HTTP 500 or times out | Three retries, then the run stops. Nothing is saved. |
| The feed is empty or shorter than it says | The run stops. Nothing is saved. |
| A dbt test fails | The run stops before publishing. |
| The table is empty, or nothing new for 26 hours | `dbt source freshness` stops the run. |
| The page does not draw | The daily job loads it in a browser first, and does not publish it. |
| Runs stop altogether | The page itself says that its data is old after 48 hours. |

In each case the previous page stays online. A forced failure ends like this:

```console
$ WAREHOUSE=/tmp/empty make data-checks
1 of 1 ERROR STALE freshness of silver.earthquakes ............................. [ERROR STALE in 0.02s]
make: *** [data-checks] Error 1
```

The pipeline logs one JSON object per line, and all steps of a run share one `run_id`. dbt prints plain text in between.

## Choices and what they cost

| Choice | Instead of | Why, and the price |
|---|---|---|
| Iceberg for silver | Plain Parquet files | Updates and deletes in one atomic commit, plus history. It needs a catalog. |
| PyIceberg | Glue with Spark | 155,618 rows do not need a cluster. It would not suit billions. |
| One incremental model | All of them | A table that is rebuilt cannot drift. The others take a fraction of a second. |
| Athena | Redshift Serverless | No cost when idle. Slower for many users at once. |
| Local Airflow | Managed Airflow (MWAA) | No environment to pay for around the clock. It only runs while the laptop does. |
| GitHub Actions for the demo | A server | Free for public repos. The start time is not guaranteed. |
| A static page | A BI tool | Nothing to log in to or keep running. No ad-hoc filters. |

## Cost

- **The demo: $0.** GitHub Actions and Pages are free for public repositories.
- **AWS: estimated at well under $1 a month, not measured,** because nothing has been deployed. [infra/README.md](infra/README.md) lists every resource with its price and source. Four guards are built in: a $5 budget sends a mail, Athena stops any query at 100 MB, the Lambda function can only run once at a time, and `infra/teardown.sh` removes everything.

## Limitations

- "Exposed" means inside a radius: 100 km from M4.5, 300 km from M5.5, 600 km from M6.5. Those radii are an assumption made for this project. They are not a seismological standard.
- The rule ignores depth, soil and building strength. A deep quake shakes the surface less than a shallow one of the same size, and the rule treats them alike.
- Distances are to the epicentre, a single point. A large quake breaks along a fault that can be hundreds of kilometres long.
- Distances assume a round earth, which is off by up to about 0.5%.
- USGS adds many quakes late. In a random sample of 120, 27 were first published more than 7 days after they happened, and the slowest took four weeks. The 7-day feed never lists those. So the daily job reads the past 10 weeks again every Monday. The newest weeks in the chart still start too low.
- The history uses today's sites. It shows how often they would have been exposed since 2006, and nothing about a real company.
- Every run replays all raw files, 107 MB with the history. That is simple and always repeatable. It takes 5 seconds on a laptop, and about 1.5 MB is added each week.

## Data and licences

Earthquake data courtesy of the U.S. Geological Survey, from the [real-time feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php) and the [event API](https://earthquake.usgs.gov/fdsnws/event/1/). USGS data is in the public domain. This project is not affiliated with USGS. The land outline comes from [Natural Earth](https://www.naturalearthdata.com/) (public domain) through [world-atlas](https://github.com/topojson/world-atlas) (ISC). Company names were made up for this project. The code is under the [MIT licence](LICENSE).

## Built with Claude Code

This project was built with [Claude Code](https://claude.com/claude-code) from a written plan. The plan fixed the business question, the stack, the acceptance tests, and the rules on cost, security and honesty ([CLAUDE.md](CLAUDE.md)). Claude Code wrote the code, the tests, the supplier list and these documents. The measured numbers on this page come from commands run on this repository. The AWS cost is an estimate and says so.
