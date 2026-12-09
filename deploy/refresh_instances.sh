#!/bin/bash

# Replace existing EC2 instances so they run the latest Python code from main.
# Existing instances do not run userdata again and do not pull GitHub changes.

set -euo pipefail

if [[ $# -lt 1 || $# -gt 3 ]]; then
  echo "Usage: $0 <stack-name> [region] [instance-warmup-seconds]"
  exit 1
fi

STACK_NAME="$1"
REGION="${2:-${AWS_DEFAULT_REGION:-us-east-1}}"
INSTANCE_WARMUP="${3:-300}"

ASG_NAME=$(aws cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='AutoScalingGroupName'].OutputValue" \
  --output text)

if [[ -z "$ASG_NAME" || "$ASG_NAME" == "None" ]]; then
  echo "Could not find the AutoScalingGroupName stack output."
  exit 1
fi

echo "Starting an instance refresh for $ASG_NAME."

REFRESH_ID=$(aws autoscaling start-instance-refresh \
  --region "$REGION" \
  --auto-scaling-group-name "$ASG_NAME" \
  --preferences "{\"MinHealthyPercentage\":100,\"InstanceWarmup\":$INSTANCE_WARMUP}" \
  --query "InstanceRefreshId" \
  --output text)

echo "Instance refresh ID: $REFRESH_ID"
echo "Waiting for all replacement instances to become healthy..."

while true; do
  STATUS=$(aws autoscaling describe-instance-refreshes \
    --region "$REGION" \
    --auto-scaling-group-name "$ASG_NAME" \
    --instance-refresh-ids "$REFRESH_ID" \
    --query "InstanceRefreshes[0].Status" \
    --output text)

  case "$STATUS" in
    Successful)
      echo "Instance refresh completed successfully."
      exit 0
      ;;
    Failed|Cancelled)
      echo "Instance refresh ended with status: $STATUS"
      exit 1
      ;;
    Pending|InProgress)
      echo "Instance refresh status: $STATUS"
      sleep 15
      ;;
    *)
      echo "Unexpected instance refresh status: $STATUS"
      exit 1
      ;;
  esac
done
