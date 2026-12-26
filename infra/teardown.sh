#!/usr/bin/env bash
# Delete everything `terraform apply` created, then list tagged resources that are left.
# Terraform shows what it will delete and asks first. The list should be empty. It never shows the
# schedule or the IAM roles, so check Terraform's own output for those.
set -euo pipefail
cd "$(dirname "$0")"
make -C .. lambda # Terraform reads the zip to hash it, even now
terraform destroy
aws resourcegroupstaggingapi get-resources --region us-east-1 --tag-filters Key=project,Values=quake-supplier-exposure \
  --query 'ResourceTagMappingList[].ResourceARN' --output text
