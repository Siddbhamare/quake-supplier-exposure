# AWS version

**Status: written and tested offline, never deployed.** CI checks the Terraform files. The tests run the Lambda handler and the Iceberg load against a fake AWS on localhost, and check that the dbt models parse as Athena SQL. The IAM policies follow the AWS documentation, but no real run has proved them complete, so expect to adjust a permission on the first deploy.

## What it creates and what it costs

List prices for us-east-1, read on 25 December 2026, and for AWS Budgets on 29 December. The monthly cost assumes one run a day.

| Resource | Purpose | Expected per month | Price source |
|---|---|---|---|
| S3 bucket: private, encrypted, public access blocked | Raw files, Iceberg tables, query results (deleted after 7 days) | under $0.10 | [$0.023 per GB, $0.005 per 1,000 writes](https://aws.amazon.com/s3/pricing/) |
| Lambda function: 256 MB, one at a time | Daily fetch | $0, inside the free tier | [400,000 GB-seconds free](https://aws.amazon.com/lambda/pricing/) |
| EventBridge schedule | Starts the function at 06:00 UTC | $0, inside the free tier | [14 million calls free](https://aws.amazon.com/eventbridge/pricing/) |
| Glue databases `silver` and `gold` | Table catalog only, no Glue jobs | $0, inside the free tier | [first million objects and requests free](https://aws.amazon.com/glue/pricing/) |
| Athena workgroup: 100 MB limit per query | dbt models and tests | about $0.15 for 100 queries a day | [$5 per TB, at least 10 MB per query](https://aws.amazon.com/athena/pricing/) |
| CloudWatch log group: 14 days | Function logs | under $0.01 | [$0.50 per GB](https://aws.amazon.com/cloudwatch/pricing/) |
| AWS Budgets: $5 a month for the whole account | A mail at $4, and when the forecast passes $5 | $0 | [alerts are free](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |
| Four IAM roles | One per component | $0 | |

`./teardown.sh` deletes all of them, then lists tagged resources that are left. The schedule and the IAM roles never appear in that list, so check Terraform's own output for them.

## Before the first deploy

1. Turn on MFA, and use IAM Identity Center or a named profile. No keys go into this repository.
2. Say who gets the budget mail: `export TF_VAR_alert_email=you@example.com`. Terraform asks for it otherwise, also when it deletes everything. Budgets update a few times a day, so they are a late warning and not a hard limit. If AWS should block new spending by itself, add a second budget by hand, for example $25, with an action that takes away the right to create resources.
3. Check the account's Lambda concurrency limit. AWS keeps 100 units unreserved, so an account with a limit of 100 or less rejects the reservation of 1. Ask for a higher limit in Service Quotas.

## Deploy

```bash
make lambda
terraform -chdir=infra init
terraform -chdir=infra plan -out plan.out   # read it
terraform -chdir=infra apply plan.out
```

## Load silver and build gold

The daily schedule only runs the fetch. The other two steps start from a laptop, each with its own role. Make one AWS profile per role, with its `role_arn` from `terraform -chdir=infra output role_arns` and your own profile as `source_profile`.

```bash
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1   # dbt reads the first, boto3 the second
export BUCKET=$(terraform -chdir=infra output -raw bucket)

# Once, with your own profile: start with every quake since 2006 instead of the past 7 days.
RAW_ROOT=data/history make history
aws s3 cp --recursive data/history "s3://$BUCKET/raw"

# As the loader. PyArrow cannot use a role profile, so hand it the role's short-lived keys.
eval "$(aws configure export-credentials --profile quake-loader --format env)"
RAW_ROOT=s3://$BUCKET/raw SILVER_CATALOG=glue ICEBERG_WAREHOUSE=s3://$BUCKET/warehouse make silver

# As the transformer. The unit tests stay on DuckDB: Athena refuses the timestamp(6) columns they create.
eval "$(aws configure export-credentials --profile quake-transformer --format env)"
ATHENA_WORKGROUP=$(terraform -chdir=infra output -raw workgroup) \
ATHENA_RESULTS=s3://$BUCKET/athena-results/ ATHENA_GOLD=s3://$BUCKET/gold/ \
  uv run dbt build --target athena --project-dir dbt --profiles-dir dbt --exclude-resource-type unit_test
```

## What it really costs

Not measured yet. The day after the first deploy:

1. In Billing and Cost Management, activate the cost allocation tag `project`. It only counts from then on.
2. After a week of daily runs, filter Cost Explorer on that tag and group by service.
3. Write the figure and its dates here and in the main README.
