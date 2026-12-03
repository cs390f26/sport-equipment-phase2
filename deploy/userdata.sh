#!/bin/bash

# Install and configure the equipment application on EC2.
# RDS and Secrets Manager are provisioned by CloudFormation.
# Logs are available at /var/log/cloud-init-output.log.

set -euo pipefail

# ==================================================
# CONFIGURATION
# ==================================================

REPO_URL="${REPO_URL:-https://github.com/cs390f26/sport-equipment-phase2.git}"
APP_DIR=/home/ec2-user/sport-equipment-phase2

# Values provided by CloudFormation.
: "${MYSQL_HOST:?Missing RDS endpoint}"
: "${DB_SECRET_ARN:?Missing Secrets Manager ARN}"
: "${AWS_DEFAULT_REGION:?Missing AWS region}"

# ==================================================
# INSTALL DEPENDENCIES
# ==================================================

yum install -y python3.12 git

# Install AWS CLI if it is not already available.
if ! command -v aws >/dev/null 2>&1; then
    yum install -y awscli-2
fi

# ==================================================
# CLONE REPOSITORY
# ==================================================

git clone --branch main "$REPO_URL" "$APP_DIR"
cd "$APP_DIR"

# ==================================================
# PYTHON ENVIRONMENT
# ==================================================

python3.12 -m venv .venv

.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .

# Support MySQL's caching_sha2_password authentication.
.venv/bin/pip install "pymysql[rsa]"

# ==================================================
# RETRIEVE DATABASE CREDENTIALS
# ==================================================

echo "Retrieving database credentials from Secrets Manager."

(
    umask 077

    cp config/example.env .env

    aws secretsmanager get-secret-value \
        --secret-id "$DB_SECRET_ARN" \
        --query SecretString \
        --output text \
        --no-cli-pager | .venv/bin/python -c '
import json
import os
import sys
from dotenv import set_key

secret = json.load(sys.stdin)

settings = {
    "MYSQL_HOST": os.environ["MYSQL_HOST"],
    "MYSQL_PORT": "3306",
    "MYSQL_USER": secret["username"],
    "MYSQL_PASSWORD": secret["password"],
    "MYSQL_DATABASE": "equipment"
}

for key, value in settings.items():
    set_key(".env", key, value, quote_mode="never")
'
)

chmod 600 .env

# Give ec2-user ownership of the application.
chown -R ec2-user:ec2-user "$APP_DIR"

# ==================================================
# WAIT FOR RDS
# ==================================================

echo "Waiting for MySQL."

.venv/bin/python scripts/wait_for_mysql.py --timeout 300

# ==================================================
# CHECK DATABASE INITIALIZATION
# ==================================================

SCHEMA_EXISTS=$(.venv/bin/python - <<'PY'
from equipment.db import EquipmentStorage
from equipment.settings import ensure_settings

storage = EquipmentStorage.from_settings(ensure_settings())

try:
    print("yes" if storage.tables_exist() else "no")
finally:
    storage.close()
PY
)

# ==================================================
# INITIALIZE DATABASE IF NEEDED
# ==================================================

if [ "$SCHEMA_EXISTS" = "no" ]; then

    echo "Creating database tables."
    .venv/bin/python scripts/create_table.py

    echo "Seeding database."
    .venv/bin/python scripts/seed.py < /dev/null

else

    echo "Database tables already exist. Skipping initialization."

fi

# ==================================================
# CONFIGURE AND START APPLICATION
# ==================================================

cp deploy/equipment.service /etc/systemd/system/

systemctl daemon-reload
systemctl enable --now equipment.service

echo "Sport equipment application deployment completed."