# Demo script: 2 minutes

Before recording: run `make run-local`, `make serve` and `make airflow`, and log in to Airflow.

| Time | On screen | Say |
|---|---|---|
| 0:00 | The live dashboard, top of the page | "A quake hits. Which of our plants and suppliers were close, and how much spend sits with them? The company is invented, the quakes are real." |
| 0:15 | The first diagram in the README | "USGS feed to raw JSON, to an Iceberg table with one row per event, to dbt marts, to this page. It runs every day." |
| 0:35 | Airflow: trigger `quake_exposure_daily`, open the graph | "Four tasks. If the data checks fail, nothing is published." |
| 1:00 | Terminal: `make dbt-local`, then the test summary | "Data tests and unit tests. This one stops a supplier from being counted twice in a week." |
| 1:20 | Dashboard: click an exposed site, then its USGS link | "Here is the answer, the distance, and the official USGS page to check it against." |
| 1:40 | `infra/main.tf`: the 100 MB limit, then `teardown.sh` | "The AWS version is in Terraform. It has a scan limit per query and one command to delete everything. It is not deployed yet." |
| 1:50 | The limitations section in the README | "Next: use the USGS shaking maps instead of a radius, so depth and soil count too." |

If the AWS version is deployed by then, show the weekly mart in the Athena console at 1:20 and read out the "Data scanned" figure.
