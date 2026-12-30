# Demo script: 2 minutes

Before recording: run `make run-local`, `make serve` and `make airflow`, and log in to Airflow.

| Time | On screen | Say |
|---|---|---|
| 0:00 | The live dashboard, top of the page | "A quake hits. Which of our plants and suppliers were close, and how much spend sits with them? The company is invented, the quakes are real." |
| 0:15 | The first diagram in the README | "USGS feed to raw JSON, to an Iceberg table with one row per event, to dbt marts, to this page. It runs every day." |
| 0:35 | Airflow: trigger `quake_exposure_daily`, open the graph | "Four tasks. If one fails, the next ones do not run." |
| 1:00 | Terminal: `make dbt-local`, then the test summary | "Data tests and unit tests. This one stops a supplier from being counted twice in a week." |
| 1:20 | Dashboard: click an exposed site, then its USGS link | "Here is the answer, the distance, and the official USGS page to check it against." |
| 1:40 | `infra/main.tf`: the 100 MB limit, then `teardown.sh` | "The AWS version is in Terraform. It has a scan limit per query and one command to delete everything. It is not deployed yet." |
| 1:50 | The limitations section in the README | "Next: use the USGS shaking maps instead of a radius, so depth and soil count too." |

In a quiet week no site is exposed. Then point at the closest quake instead at 1:20, follow its USGS link, and say how rare a quiet week is.

If the AWS version is deployed by then, show the weekly mart in the Athena console at 1:20 and read out the "Data scanned" figure.

## The 10-second clip

For the top of the README and for LinkedIn. Record the live page at 1280 x 800 without sound (on a Mac: Cmd+Shift+5), as MP4 under 10 MB.

| Second | On screen |
|---|---|
| 0 to 2 | The headline and the large number, not moving |
| 2 to 7 | Scroll to the table "Exposed sites" and click a name: the map flies to the site and its quake. In a quiet week, zoom into the map with the + button instead |
| 7 to 10 | Scroll to "The run behind this page" and stop |
