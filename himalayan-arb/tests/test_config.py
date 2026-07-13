"""Unit tests for :mod:`shared.config`.

Covers defaults, env overrides, dynamic AWS resolution behaviour, and a
repo-wide self-audit that fails if a secret-looking literal has been
committed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from shared.config import Config, resolve_aws_region
from shared.exceptions import ConfigurationError

# ---------------------------------------------------------------------------
# Config defaults
# ---------------------------------------------------------------------------


def test_config_loads_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A clean environment should give us all documented defaults."""
    # Move into a directory without a .env so pydantic-settings can't pick one up.
    monkeypatch.chdir(tmp_path)
    cfg = Config()

    assert cfg.db_url == "sqlite:///./data/himalayan.db"
    assert cfg.log_level == "INFO"
    assert cfg.environment == "local"
    assert cfg.anthropic_api_key is None
    assert cfg.agmarknet_api_key is None
    assert cfg.spices_board_daily_url == (
        "https://www.indianspices.com/marketing/price/domestic/daily-price-large.html"
    )
    assert cfg.http_user_agent.startswith("himalayan-arb/")
    assert cfg.http_timeout_seconds == 30
    assert cfg.http_max_retries == 3
    assert cfg.rate_limit_per_domain_per_hour == 6


def test_config_respects_env_vars(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Env vars must override defaults."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DB_URL", "postgresql://u:p@localhost:5432/arb")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "45")

    cfg = Config()

    assert cfg.db_url == "postgresql://u:p@localhost:5432/arb"
    assert cfg.log_level == "DEBUG"
    assert cfg.environment == "staging"
    assert cfg.http_timeout_seconds == 45


def test_secret_keys_are_secretstr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """When keys are provided they must be wrapped in SecretStr (no accidental leak)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value-123")
    cfg = Config()

    assert cfg.anthropic_api_key is not None
    # SecretStr repr must NOT reveal the value.
    assert "test-value-123" not in repr(cfg.anthropic_api_key)
    assert cfg.anthropic_api_key.get_secret_value() == "test-value-123"


# ---------------------------------------------------------------------------
# AWS resolution
# ---------------------------------------------------------------------------


def test_resolve_aws_region_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """AWS_REGION takes priority."""
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    assert resolve_aws_region() == "eu-west-1"


def test_resolve_aws_region_from_default_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Falls back to AWS_DEFAULT_REGION when AWS_REGION is unset."""
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    assert resolve_aws_region() == "ap-south-1"


def test_resolve_aws_region_fails_loudly_when_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no env AND no boto3 session region we MUST raise, not default."""
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    # Force boto3.session.Session().region_name to be None regardless of the
    # developer's local aws config.
    import boto3

    class _FakeSession:
        region_name = None

    monkeypatch.setattr(boto3.session, "Session", lambda *a, **k: _FakeSession())

    with pytest.raises(ConfigurationError) as excinfo:
        resolve_aws_region()

    msg = str(excinfo.value)
    assert "AWS region" in msg
    # Must NOT silently pick us-east-1.
    assert "us-east-1" not in msg or "refuses" in msg


# ---------------------------------------------------------------------------
# Repo self-audit — no committed secrets or hardcoded regions/accounts
# ---------------------------------------------------------------------------


# Patterns for things that MUST NOT appear as literals in the tracked source.
_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("AWS secret access key literal", re.compile(r"aws_secret_access_key\s*=\s*['\"][A-Za-z0-9/+=]{20,}")),
    ("Generic bearer token", re.compile(r"\bBearer\s+[A-Za-z0-9]{32,}\b")),
    ("data.gov.in key literal", re.compile(r"\b579b464db66ec[0-9a-f]{20,}\b")),
]

# Files/dirs to skip in the audit.
_AUDIT_SKIP_DIRS = {
    ".git",
    ".venv",
    ".ruff_cache",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "data",
}
_AUDIT_SKIP_SUFFIXES = {".db", ".sqlite", ".pyc", ".png", ".jpg", ".jpeg", ".ico"}


def _iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in _AUDIT_SKIP_DIRS for part in path.parts):
            continue
        if path.suffix in _AUDIT_SKIP_SUFFIXES:
            continue
        files.append(path)
    return files


def test_no_hardcoded_secrets_in_repo(repo_root: Path) -> None:
    """Fail if any recognisable secret pattern has been committed."""
    offenders: list[tuple[Path, str, str]] = []
    for file in _iter_repo_files(repo_root):
        # Skip this test file itself — it legitimately contains the patterns.
        if file.name == "test_config.py":
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in _SECRET_PATTERNS:
            match = pattern.search(text)
            if match:
                offenders.append((file.relative_to(repo_root), label, match.group(0)))

    assert not offenders, (
        "Committed secrets detected — rotate immediately and remove from source:\n"
        + "\n".join(f"  {p} :: {label} :: {sample[:12]}..." for p, label, sample in offenders)
    )


def test_no_hardcoded_aws_region_in_source(repo_root: Path) -> None:
    """Guard against silently defaulting to us-east-1 or similar (D-14).

    Any occurrence of a region literal in the Python source under ``shared/``,
    ``ingestion/``, ``forecast/``, ``dashboard/``, ``scripts/`` must go through
    a config field.  Test code, docs, and .env.example are allowed to mention
    regions.
    """
    region_pattern = re.compile(
        r"['\"](us|eu|ap|sa|ca|af|me)-(east|west|north|south|central|northeast|"
        r"southeast|northwest|southwest)-[12345]['\"]"
    )
    scanned_dirs = ["shared", "ingestion", "forecast", "dashboard", "scripts"]
    offenders: list[tuple[Path, str]] = []

    for d in scanned_dirs:
        base = repo_root / d
        if not base.exists():
            continue
        for py in base.rglob("*.py"):
            text = py.read_text(encoding="utf-8", errors="ignore")
            for match in region_pattern.finditer(text):
                offenders.append((py.relative_to(repo_root), match.group(0)))

    assert not offenders, (
        "Hardcoded AWS region literal(s) found — resolve dynamically via "
        "shared.config.resolve_aws_region():\n"
        + "\n".join(f"  {p} :: {sample}" for p, sample in offenders)
    )
