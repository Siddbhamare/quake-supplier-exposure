# Quake supplier exposure

[![ci](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/ci.yml/badge.svg)](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/ci.yml)
[![refresh](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/refresh.yml/badge.svg)](https://github.com/Siddbhamare/quake-supplier-exposure/actions/workflows/refresh.yml)

**[Live dashboard](https://siddbhamare.github.io/quake-supplier-exposure/)** · [dbt docs and lineage](https://siddbhamare.github.io/quake-supplier-exposure/dbt/index.html) · [Spec](SPEC.md)

When a strong earthquake hits, a purchasing team wants to know within the day which of its plants and tier-1 suppliers were close to it, and how much spend sits with them. This pipeline answers that question every day. It loads the public USGS earthquake feed, keeps one clean row per event in an Apache Iceberg table, compares new quakes with a supplier list in dbt, and publishes the answer as a page. The table goes back to 2006 and holds more than 155,000 earthquakes.

> **The company is invented.** Its 10 plants, 48 suppliers and all spend are synthetic, and every spend column says so in its name. The earthquakes are real.

<a href="https://siddbhamare.github.io/quake-supplier-exposure/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/dashboard-dark.png">
    <img alt="The dashboard on 25 December 2026: $4.7M of spend exposed, three totals, and a world map of quakes, plants and suppliers" src="docs/dashboard.png">
  </picture>
</a>

A second project, [quake-analyst-mcp](https://github.com/Siddbhamare/quake-analyst-mcp), lets Claude query ten weeks of these tables in SQL, frozen on 25 December 2026.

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

## Calculating only what changed

To find the exposed sites, every quake is compared with every site. That is the one step that grows with both, so [its dbt model](dbt/models/marts/fct_quake_site_distance.sql) is incremental. A run only takes quakes that are new or that USGS has moved, and keeps the distances that matter: to every site inside the radius, and always to the nearest one. On the first two ordinary days that was 16 and 10 quakes, and 42 on the Monday between them, when the job reads ten weeks again.

| Sites | All quakes since 2006 | A day with 20 new ones |
|---|---|---|
| 58, as here | 0.1 s | 0.01 s |
| 1,000 | 2 s | 0.02 s |
| 10,000 | 20 s | 0.03 s |

Measured with [time_distances.py](scripts/time_distances.py) on an Apple M3 Pro laptop, with random places for the extra sites. With 58 sites it saves a tenth of a second. It starts to pay with a thousand.

The price is a table that can be wrong without any error. The first version only looked for new load times. To test it, a review planted a rounding error in the loading code and then fixed it. The load times stayed the same, so 1,544 of 1,605 distances stayed wrong, with every test green.

Now each quake has a key made of everything its distances depend on: its place, its radius, the site lists, the formula and the SQL. When the key changes, the quake is compared again. On every run a dbt test also calculates all stored distances once more. And [a pytest](tests/test_incremental.py) runs the pipeline day by day and once from nothing, and compares the tables.

## Run it locally

No accounts and no keys. The shortest way only needs Docker:

```bash
git clone https://github.com/Siddbhamare/quake-supplier-exposure && cd quake-supplier-exposure
docker compose run --rm pipeline make history   # every quake since 2006: once, about a minute
docker compose up                               # then open http://localhost:8000
```

Without the second line, the page starts with the past 7 days.

Without Docker you need [uv](https://docs.astral.sh/uv/) and `make`, on macOS or Linux:

```bash
make setup
make history     # every quake since 2006: once, about 110 MB
make run-local   # fetch, silver, dbt, checks, export, docs
make serve       # http://localhost:8000
```

`make run-local` only reads the 7-day feed. Run `make backfill` once a week, and after a break of more than 7 days: it reads the past 10 weeks again. After more than 10 weeks, run `make history` again.

`make dag` runs the steps from fetch to data checks once through Airflow, and `make export` then updates the page. `make airflow` starts Airflow with its web page. Airflow gets a virtualenv of its own, because the package versions that Airflow is tested with do not fit dbt.

## Tests

`make check` runs everything below, and so does CI on every pull request and every push to `main`.

| What | How many | Examples |
|---|---|---|
| pytest | 51 | An older revision that arrives late is ignored. HTTP 500 is retried three times. Data from a missed run stops the next steps. |
| dbt data tests | 53 | Keys are unique, coordinates are in range, a supplier appears once per week |
| dbt unit tests | 6 | Magnitude 5.4 and 5.5 get different radii |

Four tests carry most of the weight:

- The whole pipeline runs on three saved USGS files, and every number about quakes, sites and weeks must match a calculation in plain Python that shares no code with it. That calculation even uses a different distance formula.
- A run a day, calculating only what changed, must end with the same tables as a rebuild from nothing.
- The distance macro must be within 1% of reference distances for three city pairs, one of them across the date line.
- The compiled dbt models must also parse as Athena SQL, although they are built on DuckDB.

## How it fails

| Problem | What happens |
|---|---|
| USGS answers HTTP 500 or does not answer | Three retries, then the run stops and does not save that answer. On Mondays the daily job goes on with the 7-day feed. |
| The feed is empty or shorter than it says | The run stops. Nothing is saved. |
| A dbt test fails | The run stops before publishing. |
| The table is empty, or nothing new for 26 hours | `dbt source freshness` stops the run. |
| The page does not draw | The daily job loads it in a browser first, and does not publish it. |
| Runs stop altogether | The page itself says that its data is old after 48 hours. |

In each case the previous page stays online. A forced failure ends like this:

```console
$ WAREHOUSE=/tmp/empty make data-checks
1 of 1 ERROR STALE freshness of silver.earthquakes ............................. [ERROR STALE in 0.02s]
...
make: *** [data-checks] Error 1
```

The pipeline logs one JSON object per line, and all steps of a run share one `run_id`. dbt prints plain text in between.

## Choices and what they cost

| Choice | Instead of | Why, and the price |
|---|---|---|
| Iceberg for silver | Plain Parquet files | Updates and deletes in one atomic commit, plus history. It needs a catalog. |
| PyIceberg | Glue with Spark | 155,000 rows do not need a cluster. It would not suit billions. |
| One incremental model | All of them | Every incremental table needs a guard of its own. The others are small enough to rebuild on every run. |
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
- USGS adds many quakes late. In a random sample of 504 quakes from January to September 2026, 143 were first published more than 7 days after they happened, and one after more than eleven weeks. The 7-day feed never lists those. So the daily job reads the past 10 weeks again every Monday. The newest weeks in the chart still start too low.
- The history uses today's sites. It shows how often they would have been exposed since 2006, and nothing about a real company.
- The history is loaded once. What USGS adds or changes more than nine weeks after a quake can be missed.
- Every run replays all raw files, about 110 MB with the history. That is simple and always repeatable. It takes 5 seconds on a laptop, and about 1.5 MB is added each week.

## Data and licences

Earthquake data courtesy of the U.S. Geological Survey, from the [real-time feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php) and the [event API](https://earthquake.usgs.gov/fdsnws/event/1/). USGS data is in the public domain. This project is not affiliated with USGS. The land outline comes from [Natural Earth](https://www.naturalearthdata.com/) (public domain) through [world-atlas](https://github.com/topojson/world-atlas) (ISC). Company names were made up for this project. The code is under the [MIT licence](LICENSE).

## Built with Claude Code

This project was built with [Claude Code](https://claude.com/claude-code) from a written plan. The plan fixed the business question, the stack, the acceptance tests, and the rules on cost, security and honesty ([CLAUDE.md](CLAUDE.md)). Claude Code wrote the code, the tests, the supplier list and these documents. The measured numbers on this page come from commands run on this repository. The AWS cost is an estimate and says so.
