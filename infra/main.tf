terraform {
  required_version = "~> 1.17"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

locals {
  name = "quake-supplier-exposure"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = local.name }
  }
}

data "aws_caller_identity" "me" {}

# One private bucket: raw/ (bronze), warehouse/ (silver), gold/, athena-results/.
resource "aws_s3_bucket" "lake" {
  bucket_prefix = "${local.name}-"
  force_destroy = true # so that `terraform destroy` leaves nothing behind to pay for
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    id     = "drop-query-results"
    status = "Enabled"
    filter {
      prefix = "athena-results/"
    }
    expiration {
      days = 7
    }
  }
}

resource "aws_glue_catalog_database" "layer" {
  for_each = toset(["silver", "gold"])
  name     = each.key
}

resource "aws_athena_workgroup" "main" {
  name          = local.name
  force_destroy = true
  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 104857600 # 100 MB
    result_configuration {
      output_location = "s3://${aws_s3_bucket.lake.bucket}/athena-results/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

output "bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "workgroup" {
  value = aws_athena_workgroup.main.name
}

output "role_arns" {
  value = { for name in ["loader", "transformer"] : name => aws_iam_role.component[name].arn }
}
