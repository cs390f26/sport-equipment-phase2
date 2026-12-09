#!/bin/bash

# Delete the static S3 website separately from the API CloudFormation stack.

set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <bucket-name>"
  exit 1
fi

BUCKET_NAME="$1"
aws s3 rb "s3://${BUCKET_NAME}" --force
