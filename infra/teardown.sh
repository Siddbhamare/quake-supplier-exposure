#!/usr/bin/env bash
# Delete everything `terraform apply` created, then list whatever still carries the project tag.
# Terraform shows what it will delete and asks first. The last command should print nothing.
set -euo pipefail
cd "$(dirname "$0")"
make -C .. lambda # Terraform reads the zip to hash it, even now
terraform destroy
aws resourcegroupstaggingapi get-resources --tag-filters Key=project,Values=quake-supplier-exposure \
  --query 'ResourceTagMappingList[].ResourceARN' --output text
