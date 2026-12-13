"""Load .env and require the settings this project needs to reach MySQL.

On EC2, DB_SECRET_ARN names the Secrets Manager secret created by
CloudFormation. The username and password are read with boto3 and kept in
memory. Local runs omit that ARN and use MYSQL_USER and MYSQL_PASSWORD from
.env instead.
"""

import json
import os

from dotenv import load_dotenv

# MYSQL_PASSWORD may be an empty string (local MySQL with no password).
REQUIRED_SETTINGS = (
    "MYSQL_HOST",
    "MYSQL_PORT",
    "MYSQL_USER",
    "MYSQL_PASSWORD",
    "MYSQL_DATABASE",
)


def ensure_settings() -> dict[str, str]:
    """Load MySQL connection settings.

    When DB_SECRET_ARN is set, username and password come from Secrets Manager
    and replace any values already in the environment. Otherwise every required
    value must already be in the environment or .env. An empty MYSQL_PASSWORD
    is allowed. Raises RuntimeError if a required setting or the secret cannot
    be read.
    """
    load_dotenv()
    secret_id = os.environ.get("DB_SECRET_ARN", "").strip()
    if secret_id:
        username, password = _credentials_from_secret(secret_id)
        os.environ["MYSQL_USER"] = username
        os.environ["MYSQL_PASSWORD"] = password
    missing = []
    for name in REQUIRED_SETTINGS:
        if name not in os.environ or (
            name != "MYSQL_PASSWORD" and not os.environ.get(name)
        ):
            missing.append(name)
    if missing:
        raise RuntimeError(
            "Missing required settings in the environment / .env: "
            + ", ".join(missing)
        )
    return {name: os.environ[name] for name in REQUIRED_SETTINGS}


def _credentials_from_secret(secret_id: str) -> tuple[str, str]:
    """Return the username and password stored in a Secrets Manager secret."""
    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError as exc:
        raise RuntimeError("boto3 is required to read the database secret.") from exc

    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    client_kwargs = {"region_name": region} if region else {}
    client = boto3.client("secretsmanager", **client_kwargs)
    try:
        response = client.get_secret_value(SecretId=secret_id)
    except (BotoCoreError, ClientError) as exc:
        raise RuntimeError(
            "Could not read the database secret from Secrets Manager."
        ) from exc
    try:
        secret = json.loads(response["SecretString"])
        username = secret["username"]
        password = secret["password"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "The database secret is missing a username or password."
        ) from exc
    if not isinstance(username, str) or not username or not isinstance(password, str):
        raise RuntimeError("The database secret is missing a username or password.")
    return username, password