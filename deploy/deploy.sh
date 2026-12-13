#!/bin/bash

# Create the API CloudFormation stack, then the separate S3 website.
# The website bucket is not a resource in the stack. The stack must finish
# first because the pages need the load balancer address.

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

REGION="${REGION:-us-east-1}"
STACK="${STACK:-sport-equipment-phase2}"
BUCKET="${BUCKET:-sport-equipment-phase2-$(whoami | tr '[:upper:]' '[:lower:]')}"
GITHUB_USERNAME="${GITHUB_USERNAME:-cs390f26}"
SSH_CIDR="${SSH_CIDR:-$(curl -fsS https://checkip.amazonaws.com)/32}"

echo "Deploying stack ${STACK} in ${REGION}."
echo "SSH access will be allowed from ${SSH_CIDR}."

aws cloudformation deploy \
  --stack-name "$STACK" \
  --template-file deploy/cloud-formation.yaml \
  --region "$REGION" \
  --parameter-overrides \
    GitHubUsername="$GITHUB_USERNAME" \
    SSHCidr="$SSH_CIDR" \
  --capabilities CAPABILITY_IAM

API_URL=$(aws cloudformation describe-stacks \
  --stack-name "$STACK" \
  --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='WebsiteURL'].OutputValue" \
  --output text)

if [[ -z "$API_URL" || "$API_URL" == "None" ]]; then
  echo "Could not read the WebsiteURL stack output."
  exit 1
fi

echo "Load balancer address: ${API_URL}"

bash deploy/create_website.sh "$BUCKET" "$API_URL" "$REGION"