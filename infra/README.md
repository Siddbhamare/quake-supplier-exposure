# AWS version

**Status: written and tested offline, never deployed.** CI checks the Terraform files. The tests run the Lambda handler and the Iceberg load against a fake AWS on localhost, and check that the dbt models are valid Athena SQL. The IAM policies follow the AWS documentation, but no real run has proved them complete, so expect to adjust a permission on the first deploy.

## What it creates and what it costs

List prices for us-east-1, read on 25 December 2026. The monthly cost assumes one run a day.

| Resource | Purpose | Expected per month | Price source |
|---|---|---|---|
| S3 bucket: private, encrypted, public access blocked | Raw files, Iceberg tables, query results (deleted after 7 days) | under $0.10 | [$0.023 per GB, $0.005 per 1,000 writes](https://aws.amazon.com/s3/pricing/) |
| Lambda function: 256 MB, one at a time | Daily fetch | $0, inside the free tier | [400,000 GB-seconds free](https://aws.amazon.com/lambda/pricing/) |
| EventBridge schedule | Starts the function at 06:00 UTC | $0, inside the free tier | [14 million calls free](https://aws.amazon.com/eventbridge/pricing/) |
| Glue databases `silver` and `gold` | Table catalog only, no Glue jobs | $0, inside the free tier | [first million objects and requests free](https://aws.amazon.com/glue/pricing/) |
| Athena workgroup: 100 MB limit per query | dbt models and tests | about $0.15 for 100 queries a day | [$5 per TB, at least 10 MB per query](https://aws.amazon.com/athena/pricing/) |
| CloudWatch log group: 14 days | Function logs | under $0.01 | [$0.50 per GB](https://aws.amazon.com/cloudwatch/pricing/) |
| Four IAM roles | One per component | $0 | |

`./teardown.sh` deletes all of them and then lists anything that still carries the project tag.

## Before the first deploy

1. Turn on MFA, and use IAM Identity Center or a named profile. No keys go into this repository.
2. In AWS Budgets, create a $10 alert and a $25 budget with an IAM deny action. Budgets update a few times a day, so they are a late guard and not a hard limit.
3. Check the account's Lambda concurrency limit. AWS keeps 100 units unreserved, so an account with a limit of 100 or less rejects the reservation of 1. Ask for a higher limit in Service Quotas.

## Deploy

```bash
make lambda
terraform -chdir=infra init
terraform -chdir=infra plan -out plan.out   # read it
terraform -chdir=infra apply plan.out
```

## Load silver and build gold

The daily schedule only runs the fetch. The other two steps start from a laptop, each with its own role (`terraform output role_arns`).

```bash
export AWS_REGION=us-east-1 BUCKET=$(terraform -chdir=infra output -raw bucket)

# with the loader role
RAW_ROOT=s3://$BUCKET/raw SILVER_CATALOG=glue ICEBERG_WAREHOUSE=s3://$BUCKET/warehouse make silver

# with the transformer role
ATHENA_WORKGROUP=$(terraform -chdir=infra output -raw workgroup) \
ATHENA_RESULTS=s3://$BUCKET/athena-results/ ATHENA_GOLD=s3://$BUCKET/gold/ \
  uv run dbt build --target athena --project-dir dbt --profiles-dir dbt
```
