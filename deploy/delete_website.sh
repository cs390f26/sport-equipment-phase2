#!/bin/bash

# Delete the static S3 website separately from the API CloudFormation stack.

set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <bucket-name>"
  exit 1
fi

BUCKET_NAME="$1"

if aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null 2>&1; then
  aws s3 rb "s3://${BUCKET_NAME}" --force
else
  echo "Website bucket s3://${BUCKET_NAME} is already gone."
fi