"""Application configuration for himalayan-arb (MVP-Zero).

All runtime configuration MUST flow through :class:`Config`.  There are NO
hardcoded URLs, regions, account ids, or credentials anywhere else in the code
base — every such value is either a field on this class or resolved
dynamically at runtime via the ``resolve_aws_*`` helpers.

Environment variables (read from ``.env`` if present, else the process env):

+-------------------------------------+---------------------------------------------+----------------------------+
| Variable                            | Purpose                                     | Needed at                  |
+=====================================+=============================================+============================+
| ``DB_URL``                          | SQLAlchemy URL. SQLite by default; may be   | MVP-Zero (Unit 2)          |
|                                     | swapped for postgresql://... for docker.    |                            |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``LOG_LEVEL``                       | ``DEBUG`` / ``INFO`` / ``WARNING`` / ...    | MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``ENVIRONMENT``                     | ``local`` / ``dev`` / ``staging`` / ``prod``| MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``ANTHROPIC_API_KEY``               | Claude access for LLM extraction agent.     | Unit 4 (Sprint 3)          |
|                                     | TODO(config): not required for MVP-Zero.    |                            |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``AGMARKNET_API_KEY``               | data.gov.in key for Agmarknet dataset.      | Unit 3 expansion (Sprint 2)|
|                                     | TODO(config): not required for MVP-Zero.    |                            |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``SPICES_BOARD_DAILY_URL``          | Source URL for cardamom daily prices.       | MVP-Zero (Unit 3)          |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``HTTP_USER_AGENT``                 | Polite scraper UA header.                   | MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``HTTP_TIMEOUT_SECONDS``            | Per-request timeout for outbound HTTP.      | MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``HTTP_MAX_RETRIES``                | Retry budget for transient failures.        | MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``RATE_LIMIT_PER_DOMAIN_PER_HOUR``  | Max requests/hour to any single domain.     | MVP-Zero                   |
+-------------------------------------+---------------------------------------------+----------------------------+
| ``AWS_REGION`` / ``AWS_DEFAULT_REGION`` | Resolved dynamically per D-14.          | Unit 1 deploy (Sprint 6+)  |
+-------------------------------------+---------------------------------------------+----------------------------+

See ``SETUP.md`` for step-by-step registration of the deferred keys.
"""

from __future__ import annotations

import os
from typing import Any

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.exceptions import ConfigurationError


class Config(BaseSettings):
    """Central application configuration (env-driven, no hardcoded values)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------ storage
    db_url: str = Field(
        default="sqlite:///./data/himalayan.db",
        description=(
            "SQLAlchemy connection URL. Defaults to a local SQLite file under "
            "./data/. Set to postgresql://user:pass@host:5432/dbname to run "
            "against Postgres (docker-compose provides one)."
        ),
    )

    # ------------------------------------------------------------------ runtime
    log_level: str = Field(
        default="INFO",
        description="Root log level (DEBUG/INFO/WARNING/ERROR).",
    )
    environment: str = Field(
        default="local",
        description="Deployment environment: local | dev | staging | prod.",
    )

    # ---------------------------------------------------------- deferred secrets
    # TODO(config): Populate ANTHROPIC_API_KEY when we reach Unit 4 (Sprint 3).
    #               See SETUP.md > 'Required at Unit 4'.
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        description=(
            "Anthropic Claude API key. Required at Unit 4 Extraction Agent. "
            "Register at console.anthropic.com. Not needed for MVP-Zero."
        ),
    )
    # TODO(config): Populate AGMARKNET_API_KEY when we reach Unit 3 expansion.
    #               See SETUP.md > 'Required at Unit 3'.
    agmarknet_api_key: SecretStr | None = Field(
        default=None,
        description=(
            "data.gov.in Agmarknet dataset key. Required at Unit 3 expansion "
            "for Agmarknet ginger data. Register free at data.gov.in. "
            "Not needed for MVP-Zero."
        ),
    )

    # ---------------------------------------------------------------- ingestion
    spices_board_daily_url: str = Field(
        default="https://www.indianspices.com/marketing/price/domestic/daily-price.html",
        description="Spices Board India daily domestic price page (HTML source).",
    )
    http_user_agent: str = Field(
        default="himalayan-arb/0.1 (+contact:operator@himalayan-arb.local)",
        description="Polite User-Agent sent with all outbound HTTP requests.",
    )
    http_timeout_seconds: int = Field(
        default=30,
        ge=1,
        le=300,
        description="Per-request HTTP timeout in seconds.",
    )
    http_max_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Maximum retry attempts on transient HTTP failures.",
    )
    rate_limit_per_domain_per_hour: int = Field(
        default=6,
        ge=1,
        description="Maximum outbound requests per hour to any single domain.",
    )


# ---------------------------------------------------------------------------
# Dynamic AWS resolution (D-14: never hardcode account or region).
# ---------------------------------------------------------------------------


def resolve_aws_region() -> str:
    """Resolve the active AWS region dynamically.

    Resolution order:
        1. ``AWS_REGION`` environment variable.
        2. ``AWS_DEFAULT_REGION`` environment variable.
        3. ``boto3.session.Session().region_name`` (honours SSO / profile).

    Raises
    ------
    ConfigurationError
        If none of the above yields a region.  We deliberately do NOT fall
        back to ``us-east-1`` — silent defaulting has bitten us before (D-14).

    Returns
    -------
    str
        The resolved region name (e.g. ``us-west-2``).
    """
    for var in ("AWS_REGION", "AWS_DEFAULT_REGION"):
        value = os.environ.get(var)
        if value:
            return value

    try:
        import boto3  # local import: boto3 is only needed once we touch AWS
    except ImportError:  # pragma: no cover - boto3 is pinned, but be defensive
        raise ConfigurationError(
            "AWS region not set and boto3 is unavailable. "
            "Set AWS_REGION (or AWS_DEFAULT_REGION) in your environment, "
            "or configure an AWS SSO profile and run `aws sso login`."
        ) from None

    region = boto3.session.Session().region_name
    if region:
        return region

    raise ConfigurationError(
        "Unable to resolve AWS region. Set AWS_REGION (or AWS_DEFAULT_REGION) "
        "explicitly, or configure a default region via `aws configure` / "
        "an SSO profile. himalayan-arb refuses to silently default to us-east-1.",
        context={"checked": ["AWS_REGION", "AWS_DEFAULT_REGION", "boto3_session"]},
    )


def resolve_aws_account_id() -> str | None:
    """Resolve the current AWS account id via ``sts:GetCallerIdentity``.

    Returns
    -------
    str | None
        The 12-digit account id, or ``None`` if boto3 / credentials are not
        available (MVP-Zero: we do not require AWS yet).

    Notes
    -----
    We never hardcode the account id (D-14).  This helper is called lazily so
    that MVP-Zero can run offline without any AWS credentials configured.
    """
    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
    except ImportError:  # pragma: no cover
        return None

    try:
        sts = boto3.client("sts", region_name=resolve_aws_region())
        identity: dict[str, Any] = sts.get_caller_identity()
        return identity.get("Account")
    except (NoCredentialsError, BotoCoreError, ClientError, ConfigurationError):
        # MVP-Zero: no AWS credentials configured yet — that's fine.
        return None


__all__ = ["Config", "resolve_aws_region", "resolve_aws_account_id"]


if __name__ == "__main__":
    # Quick manual debug: dump the effective config (never secrets).
    print(  # noqa: T201 - explicit CLI debug entry point
        Config().model_dump(exclude={"anthropic_api_key", "agmarknet_api_key"})
    )
