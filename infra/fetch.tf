# The daily fetch. `make lambda` builds the zip.
resource "aws_lambda_function" "fetch" {
  function_name                  = "${local.name}-fetch"
  role                           = aws_iam_role.component["fetch"].arn
  runtime                        = "python3.12"
  handler                        = "ingest.lambda_handler.handler"
  filename                       = "${path.module}/build/lambda.zip"
  source_code_hash               = filebase64sha256("${path.module}/build/lambda.zip")
  memory_size                    = 256
  timeout                        = 90 # four tries of 10 s each, plus the waits between them
  reserved_concurrent_executions = 1
  environment {
    variables = { BUCKET = aws_s3_bucket.lake.bucket }
  }
}

resource "aws_cloudwatch_log_group" "fetch" {
  name              = "/aws/lambda/${local.name}-fetch"
  retention_in_days = 14
}

resource "aws_scheduler_schedule" "daily" {
  name                = "${local.name}-daily"
  schedule_expression = "cron(0 6 * * ? *)" # 06:00 UTC
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = aws_lambda_function.fetch.arn
    role_arn = aws_iam_role.component["schedule"].arn
  }
}
