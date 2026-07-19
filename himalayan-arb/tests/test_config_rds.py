"""Tests for the Aurora/RDS -> DB_URL assembly in shared.config.Config.

In AWS the Fargate task defs inject RDS_* env/secret parts; Config assembles a
postgresql+psycopg:// URL from them when DB_URL is left at its SQLite default.
An explicit DB_URL must always win. This logic is deploy-critical (without it
containers silently use ephemeral SQLite), so it's covered here.
"""

from __future__ import annotations

import pytest

from shared.config import Config
from shared.exceptions import ConfigurationError


def test_assembles_postgres_url_from_rds_parts() -> None:
    cfg = Config(
        rds_cluster_endpoint="db.example.rds.amazonaws.com",
        rds_port=5432,
        rds_database="himalayan",
        rds_username="himalayan",
        rds_password="p@ss/w rd",  # special chars must be URL-encoded
    )
    assert cfg.db_url == (
        "postgresql+psycopg://himalayan:p%40ss%2Fw+rd@"
        "db.example.rds.amazonaws.com:5432/himalayan"
    )


def test_explicit_db_url_wins_over_rds() -> None:
    cfg = Config(
        db_url="sqlite:///./data/explicit.db",
        rds_cluster_endpoint="db.example.rds.amazonaws.com",
        rds_username="u",
        rds_password="p",
        rds_database="d",
    )
    assert cfg.db_url == "sqlite:///./data/explicit.db"


def test_default_stays_sqlite_without_rds() -> None:
    assert Config().db_url.startswith("sqlite:///")


def test_incomplete_rds_parts_raise() -> None:
    with pytest.raises(ConfigurationError):
        # endpoint present but username/password/database missing
        Config(rds_cluster_endpoint="db.example.rds.amazonaws.com")
