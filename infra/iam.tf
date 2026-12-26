# One role per component. None of them can write outside this project's bucket, databases and workgroup.
locals {
  glue = "arn:aws:glue:${var.region}:${data.aws_caller_identity.me.account_id}"

  trusted = {
    schedule    = { Service = "scheduler.amazonaws.com" }
    fetch       = { Service = "lambda.amazonaws.com" }
    loader      = { AWS = data.aws_caller_identity.me.account_id } # people in this account who may assume roles
    transformer = { AWS = data.aws_caller_identity.me.account_id }
  }

  allowed = {
    schedule = [
      { Action = "lambda:InvokeFunction", Resource = aws_lambda_function.fetch.arn },
    ]

    fetch = [
      { Action = "s3:PutObject", Resource = "${aws_s3_bucket.lake.arn}/raw/*" },
      { Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.fetch.arn}:*" },
    ]

    # PyIceberg: raw/ to the silver table.
    loader = [
      # Without ListBucket, S3 answers 403 instead of 404 when a file does not exist yet.
      { Action = "s3:ListBucket", Resource = aws_s3_bucket.lake.arn },
      { Action = "s3:GetObject", Resource = "${aws_s3_bucket.lake.arn}/raw/*" },
      {
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
        Resource = "${aws_s3_bucket.lake.arn}/warehouse/*"
      },
      {
        Action   = ["glue:GetDatabase", "glue:GetTable", "glue:CreateTable", "glue:UpdateTable"]
        Resource = ["${local.glue}:catalog", "${local.glue}:database/silver", "${local.glue}:table/silver/*"]
      },
    ]

    # dbt on Athena: reads silver, writes gold.
    transformer = [
      { Action = ["s3:ListBucket", "s3:GetBucketLocation"], Resource = aws_s3_bucket.lake.arn },
      { Action = "s3:GetObject", Resource = "${aws_s3_bucket.lake.arn}/warehouse/*" },
      {
        Action = [
          "s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts",
        ]
        Resource = ["${aws_s3_bucket.lake.arn}/gold/*", "${aws_s3_bucket.lake.arn}/athena-results/*"]
      },
      # Athena itself must be able to see the `default` database, and dbt lists the databases.
      { Action = ["glue:GetDatabase", "glue:GetDatabases"], Resource = ["${local.glue}:catalog", "${local.glue}:database/*"] },
      {
        Action   = ["glue:GetTable", "glue:GetTables", "glue:GetPartitions"]
        Resource = ["${local.glue}:catalog", "${local.glue}:database/silver", "${local.glue}:table/silver/*"]
      },
      {
        Action = [
          "glue:GetTable", "glue:GetTables", "glue:GetPartitions", "glue:GetTableVersions", "glue:CreateTable",
          "glue:UpdateTable", "glue:DeleteTable", "glue:DeleteTableVersion",
        ]
        Resource = ["${local.glue}:catalog", "${local.glue}:database/gold", "${local.glue}:table/gold/*"]
      },
      {
        Action = [
          "athena:GetWorkGroup", "athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults",
          "athena:StopQueryExecution",
        ]
        Resource = aws_athena_workgroup.main.arn
      },
    ]
  }
}

resource "aws_iam_role" "component" {
  for_each = local.trusted
  name     = "${local.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = each.value
      # A service may only act for this account. People do not send this key, hence IfExists.
      Condition = { StringEqualsIfExists = { "aws:SourceAccount" = data.aws_caller_identity.me.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "component" {
  for_each = local.allowed
  role     = aws_iam_role.component[each.key].id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [for statement in each.value : merge({ Effect = "Allow" }, statement)]
  })
}
