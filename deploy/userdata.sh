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
# WRITE NON-SECRET DATABASE SETTINGS
# ==================================================

# The password stays in Secrets Manager. ensure_settings() reads it with boto3
# when DB_SECRET_ARN is set. AWS_DEFAULT_REGION is recorded because Gunicorn
# starts later from this file and does not inherit the boot-script environment.

echo "Writing database settings."

cat > .env <<EOF
MYSQL_HOST=${MYSQL_HOST}
MYSQL_PORT=3306
MYSQL_DATABASE=equipment
DB_SECRET_ARN=${DB_SECRET_ARN}
AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION}
EOF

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

echo "Checking database initialization."

.venv/bin/python scripts/initialize_database.py

# ==================================================
# CONFIGURE AND START APPLICATION
# ==================================================

cp deploy/equipment.service /etc/systemd/system/

systemctl daemon-reload
systemctl enable --now equipment.service

echo "Sport equipment application deployment completed."