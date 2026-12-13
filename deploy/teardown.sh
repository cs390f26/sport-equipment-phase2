#!/bin/bash

# Delete the S3 website first, then the API CloudFormation stack.
# The website bucket is not a resource in the stack, so stack deletion
# does not remove it.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REGION="${REGION:-us-east-1}"
STACK="${STACK:-sport-equipment-phase2}"
BUCKET="${BUCKET:-sport-equipment-phase2-$(whoami | tr '[:upper:]' '[:lower:]')}"

bash deploy/delete_website.sh "$BUCKET"

STACK_STATUS=$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --region "$REGION" \
  --query "Stacks[0].StackStatus" \
  --output text 2>/dev/null || true)

if [[ -z "$STACK_STATUS" || "$STACK_STATUS" == "None" ]]; then
  echo "Stack ${STACK} is already gone."
  exit 0
fi

echo "Deleting stack ${STACK} in ${REGION}."

aws cloudformation delete-stack \
  --stack-name "$STACK" \
  --region "$REGION"

aws cloudformation wait stack-delete-complete \
  --stack-name "$STACK" \
  --region "$REGION"

echo "Deleted stack ${STACK}."