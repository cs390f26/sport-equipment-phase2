#!/bin/bash

set -euo pipefail

REPO_URL="https://github.com/cs390f26/sport-equipment-monolith.git"
APP_DIR=/home/ec2-user/sport-equipment-monolith

yum install -y python3.12 git

git clone "$REPO_URL" "$APP_DIR"
cd "$APP_DIR"

python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .

cp config/example.env .env
chmod 600 .env

chown -R ec2-user:ec2-user "$APP_DIR"

cp deploy/equipment.service /etc/systemd/system/
systemctl daemon-reload