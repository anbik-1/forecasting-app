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
| ``AGMARKNET_BASE_URL``              | Source URL for Agmarknet ginger prices.     | Unit 3 expansion (Sprint 2)|
+-------------------------------------+---------------------------------------------+----------------------------+
| ``KATHMANDU_POST_RSS_URL``          | RSS feed for Nepali news signals.           | Unit 3 expansion (Sprint 2)|
+-------------------------------------+---------------------------------------------+----------------------------+
| ``KALIMATI_API_URL``                | Kathmandu wholesale price wrapper API.      | Unit 3 expansion (Sprint 2)|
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
from typing import Any, Literal
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.exceptions import ConfigurationError

#: Default local SQLite URL. Also the sentinel the RDS-assembly validator uses
#: to decide whether DB_URL was left unset (Aurora URL assembled) or explicitly
#: overridden (respected as-is).
_DEFAULT_SQLITE_URL = "sqlite:///./data/himalayan.db"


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
        default=_DEFAULT_SQLITE_URL,
        description=(
            "SQLAlchemy connection URL. Defaults to a local SQLite file under "
            "./data/. Set to postgresql+psycopg://user:pass@host:5432/dbname to "
            "run against Postgres (docker-compose provides one). In AWS this is "
            "assembled automatically from the RDS_* vars below when left at the "
            "SQLite default (see the model validator)."
        ),
    )
    # Aurora/RDS connection parts, injected by the CDK Fargate task defs
    # (endpoint/port/database as env; username/password as Secrets-Manager-backed
    # secrets). When present and DB_URL is left at its SQLite default, the
    # validator below assembles a postgresql+psycopg:// URL from them. Kept as
    # discrete fields (not a hardcoded URL) per the zero-hardcoded-values rule.
    rds_cluster_endpoint: str | None = Field(default=None)
    rds_port: int = Field(default=5432)
    rds_database: str | None = Field(default=None)
    rds_username: str | None = Field(default=None)
    rds_password: SecretStr | None = Field(default=None)

    @model_validator(mode="after")
    def _assemble_db_url_from_rds(self) -> "Config":
        """Assemble a Postgres URL from the RDS_* parts when DB_URL is unset.

        Fires only when ``db_url`` is still the SQLite default AND an RDS
        endpoint is present (the AWS Fargate case). An explicitly set ``DB_URL``
        always wins — this never overrides an operator-provided URL.
        """
        if self.db_url == _DEFAULT_SQLITE_URL and self.rds_cluster_endpoint:
            if not (self.rds_username and self.rds_password and self.rds_database):
                raise ConfigurationError(
                    "RDS_CLUSTER_ENDPOINT is set but RDS_USERNAME / RDS_PASSWORD / "
                    "RDS_DATABASE are incomplete — cannot assemble the Aurora URL."
                )
            user = quote_plus(self.rds_username)
            pwd = quote_plus(self.rds_password.get_secret_value())
            self.db_url = (
                f"postgresql+psycopg://{user}:{pwd}@"
                f"{self.rds_cluster_endpoint}:{self.rds_port}/{self.rds_database}"
            )
        return self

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
    anthropic_model: str = Field(
        default="claude-sonnet-4-6",
        description=(
            "Model identifier passed to langchain-anthropic ChatAnthropic. "
            "MUST be a valid Anthropic model slug. Never hardcode this outside "
            "shared.config — read it from Config everywhere. (Was "
            "'claude-sonnet-4-6-latest' — an invalid slug the API rejects; the "
            "'-latest' suffix is a Bedrock/Vertex alias convention, not an "
            "Anthropic-API model id.)"
        ),
    )

    # ------------------------------------------------------ LLM provider (Bedrock)
    # The extraction agent (Unit 4) and Layer B reasoning (Unit 6) talk to an
    # LLM through shared.llm_client.get_llm_client(). ``llm_provider`` selects
    # the backend; default 'anthropic' preserves the historical direct-API path.
    # Set 'bedrock' to route through AWS Bedrock's Converse API instead (used
    # when there is no Anthropic model access on Bedrock, so a non-Claude model
    # such as Mistral Large 3 is invoked via an application inference profile).
    llm_provider: Literal["anthropic", "bedrock"] = Field(
        default="anthropic",
        description=(
            "LLM backend selector: 'anthropic' (direct Claude API) or 'bedrock' "
            "(AWS Bedrock Converse API). Env: LLM_PROVIDER."
        ),
    )
    bedrock_model_id: str | None = Field(
        default=None,
        description=(
            "Bedrock model id OR application-inference-profile ARN passed to "
            "langchain-aws ChatBedrockConverse (e.g. an "
            "'arn:aws:bedrock:<region>:<acct>:application-inference-profile/...' "
            "for Mistral Large 3). Required when llm_provider='bedrock'. "
            "Env: BEDROCK_MODEL_ID. AWS region is resolved dynamically via "
            "resolve_aws_region() (D-14), never hardcoded here."
        ),
    )
    bedrock_model_label: str = Field(
        default="mistral-large-3",
        description=(
            "Short human-readable slug recorded in llm_calls.model and used for "
            "pricing lookup in shared.costs.MODEL_PRICING (the inference-profile "
            "ARN is too long/brittle to key on). Env: BEDROCK_MODEL_LABEL."
        ),
    )
    bedrock_provider: str | None = Field(
        default=None,
        description=(
            "Bedrock model provider/family (e.g. 'mistral', 'meta', 'amazon', "
            "'cohere'). REQUIRED when bedrock_model_id is an inference-profile "
            "ARN — ChatBedrockConverse cannot infer the family from an ARN. "
            "Leave unset only when bedrock_model_id is a bare foundation-model "
            "id that already encodes the provider. Env: BEDROCK_PROVIDER."
        ),
    )
    bedrock_structured_output_method: Literal[
        "tool_calling", "json_schema", "json_mode"
    ] = Field(
        default="tool_calling",
        description=(
            "How RealBedrockClient forces schema-conforming output. "
            "'tool_calling' (Converse toolConfig — the default, works for "
            "Mistral Large 3 and other tool-use-capable models); fall back to "
            "'json_schema' or 'json_mode' for models with weaker tool support. "
            "Env: BEDROCK_STRUCTURED_OUTPUT_METHOD."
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
        default="https://www.indianspices.com/marketing/price/domestic/daily-price-large.html",
        description=(
            "Spices Board India large-cardamom daily auction price page "
            "(HTML source). The pre-2026 daily-price.html page no longer "
            "carries the large-cardamom table."
        ),
    )
    agmarknet_base_url: str = Field(
        default="https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070",
        description=(
            "data.gov.in Agmarknet (Variety-wise Daily Market Prices) resource URL. "
            "Requires ``agmarknet_api_key`` at request time (see SETUP.md)."
        ),
    )
    kathmandu_post_rss_url: str = Field(
        default="https://kathmandupost.com/rss",
        description="Kathmandu Post main RSS feed URL (used by ingestion.kathmandu_post).",
    )
    kalimati_api_url: str = Field(
        default="https://kalimati.rate.pipeit.com.np/api/v1/wholesale",
        description=(
            "Kalimati wholesale rate API (adityathebe/kalimati-rate wrapper). "
            "Fallback source only — the official page below is primary. "
            "Best-effort: unreachable / 404 responses are logged and treated as empty."
        ),
    )
    kalimati_official_url: str = Field(
        default="https://kalimatimarket.gov.np/price",
        description=(
            "Official Kalimati Fruits & Vegetable Market daily price page "
            "(Nepali-language HTML, Devanagari numerals). Primary Kalimati "
            "source; the community wrapper above is the fallback."
        ),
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

    # ------------------------------------------------------------------ alerting
    # All alert-delivery config is optional; each channel no-ops with a warning
    # log when its config is missing (see ``alerting/channels.py``).
    alert_email_to: str | None = Field(
        default=None,
        description=(
            "Destination email for EmailChannel (SES). Channel is a no-op if unset."
        ),
    )
    alert_email_from: str | None = Field(
        default=None,
        description=(
            "SES verified sender identity used by EmailChannel."
            " Required alongside ``alert_email_to`` for email delivery."
        ),
    )
    telegram_bot_token: SecretStr | None = Field(
        default=None,
        description="Telegram bot token for TelegramChannel; channel is a no-op if unset.",
    )
    telegram_chat_id: str | None = Field(
        default=None,
        description="Telegram chat id (numeric) for TelegramChannel; no-op if unset.",
    )
    slack_webhook_url: SecretStr | None = Field(
        default=None,
        description="Incoming Slack webhook URL for SlackWebhookChannel; no-op if unset.",
    )
    alerts_log_path: str = Field(
        default="data/alerts.log",
        description="Local log-file path for LogFileChannel (created on first write).",
    )
    alert_dedup_window_hours: int = Field(
        default=24,
        ge=1,
        description="Suppression window (hours) per deduplication_key in alerts_sent.",
    )

    # ------------------------------------------------------------------ cost gate
    llm_daily_cost_ceiling_usd: float = Field(
        default=10.0,
        ge=0.0,
        description=(
            "Daily LLM cost ceiling (USD). LLMCostSpikeRule fires when the sum "
            "of today's llm_calls exceeds this threshold."
        ),
    )

    # ------------------------------------------------------------------ staleness
    stale_source_default_hours: int = Field(
        default=24,
        ge=1,
        description=(
            "Default staleness threshold for sources_registry.last_success_at "
            "(cardamom/ginger). Amriso uses ``stale_source_amriso_hours``."
        ),
    )
    stale_source_amriso_hours: int = Field(
        default=168,
        ge=1,
        description="Staleness threshold for the amriso (broom_grass) source.",
    )
    unresolved_conflict_age_days: int = Field(
        default=7,
        ge=1,
        description="Age (days) after which unresolved conflicts trigger a warning.",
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
