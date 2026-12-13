#!/bin/bash

# Create a public S3 website bucket and upload the static UI.
# This bucket and its lifecycle are intentionally separate from the API stack.

set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 <bucket-name> <api-url> [region]"
  exit 1
fi

BUCKET_NAME="$1"
API_URL="${2%/}"
REGION="${3:-${AWS_DEFAULT_REGION:-us-east-1}}"

if [[ "$API_URL" != http://* && "$API_URL" != https://* ]]; then
  echo "API URL must start with http:// or https://"
  exit 1
fi

if aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null 2>&1; then
  echo "Bucket s3://${BUCKET_NAME} already exists. Updating its website files."
else
  echo "Creating website bucket s3://${BUCKET_NAME} in ${REGION}."
  if [[ "$REGION" == "us-east-1" ]]; then
    aws s3api create-bucket --bucket "$BUCKET_NAME" --region "$REGION"
  else
    aws s3api create-bucket \
      --bucket "$BUCKET_NAME" \
      --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION"
  fi
fi

# Permit public reads for the website bucket, while leaving the API stack isolated.
aws s3api put-public-access-block \
  --bucket "$BUCKET_NAME" \
  --public-access-block-configuration \
  "BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false"

aws s3 website "s3://${BUCKET_NAME}" --index-document equipment.html --error-document equipment.html

POLICY_FILE=$(mktemp)
cat > "$POLICY_FILE" <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "PublicReadForWebsite",
      "Effect": "Allow",
      "Principal": "*",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::${BUCKET_NAME}/*"
    }
  ]
}
EOF
aws s3api put-bucket-policy --bucket "$BUCKET_NAME" --policy "file://${POLICY_FILE}"
rm -f "$POLICY_FILE"

UPLOAD_DIR=$(mktemp -d)
cp -R src/ui/. "$UPLOAD_DIR/"
sed "s#__EQUIPMENT_API_URL__#${API_URL}#" "$UPLOAD_DIR/config.js" > "$UPLOAD_DIR/config.js.new"
mv "$UPLOAD_DIR/config.js.new" "$UPLOAD_DIR/config.js"

aws s3 sync "$UPLOAD_DIR" "s3://${BUCKET_NAME}" --delete
rm -rf "$UPLOAD_DIR"

echo "Website URL: http://${BUCKET_NAME}.s3-website-${REGION}.amazonaws.com/equipment.html"