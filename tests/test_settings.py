"""Settings load from .env locally and from Secrets Manager when an ARN is set."""

import json

import boto3
import pytest
from botocore.exceptions import ClientError

from equipment.settings import ensure_settings

SECRET_ARN = "arn:aws:secretsmanager:us-east-1:123456789012:secret:equipment-db"


def _local_env(monkeypatch):
    monkeypatch.setattr("equipment.settings.load_dotenv", lambda: None)
    monkeypatch.delenv("DB_SECRET_ARN", raising=False)
    monkeypatch.setenv("MYSQL_HOST", "127.0.0.1")
    monkeypatch.setenv("MYSQL_PORT", "3306")
    monkeypatch.setenv("MYSQL_USER", "root")
    monkeypatch.setenv("MYSQL_PASSWORD", "")
    monkeypatch.setenv("MYSQL_DATABASE", "equipment")


def test_local_settings_come_from_the_environment(monkeypatch):
    _local_env(monkeypatch)
    settings = ensure_settings()
    assert settings["MYSQL_USER"] == "root"
    assert settings["MYSQL_PASSWORD"] == ""
    assert settings["MYSQL_HOST"] == "127.0.0.1"


def test_secret_arn_replaces_username_and_password(monkeypatch):
    _local_env(monkeypatch)
    monkeypatch.setenv("DB_SECRET_ARN", SECRET_ARN)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("MYSQL_USER", "root")
    monkeypatch.setenv("MYSQL_PASSWORD", "local-password")

    class FakeClient:
        def get_secret_value(self, SecretId):
            assert SecretId == SECRET_ARN
            return {
                "SecretString": json.dumps(
                    {"username": "admin", "password": "generated-password"}
                )
            }

    def fake_client(service_name, **kwargs):
        assert service_name == "secretsmanager"
        assert kwargs["region_name"] == "us-east-1"
        return FakeClient()

    monkeypatch.setattr(boto3, "client", fake_client)
    settings = ensure_settings()
    assert settings["MYSQL_USER"] == "admin"
    assert settings["MYSQL_PASSWORD"] == "generated-password"
    assert settings["MYSQL_HOST"] == "127.0.0.1"


def test_secret_read_failure_raises(monkeypatch):
    _local_env(monkeypatch)
    monkeypatch.setenv("DB_SECRET_ARN", SECRET_ARN)

    class FakeClient:
        def get_secret_value(self, SecretId):
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
                "GetSecretValue",
            )

    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: FakeClient())
    with pytest.raises(RuntimeError, match="Could not read the database secret"):
        ensure_settings()


def test_secret_missing_password_raises(monkeypatch):
    _local_env(monkeypatch)
    monkeypatch.setenv("DB_SECRET_ARN", SECRET_ARN)

    class FakeClient:
        def get_secret_value(self, SecretId):
            return {"SecretString": json.dumps({"username": "admin"})}

    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: FakeClient())
    with pytest.raises(RuntimeError, match="missing a username or password"):
        ensure_settings()
