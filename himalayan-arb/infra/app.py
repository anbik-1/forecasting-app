"""CDK v2 app entry point for himalayan-arb (Unit 1).

Reads context and environment to resolve the target AWS ``account`` and
``region`` **dynamically** — never from a hardcoded literal (D-14).

Context inputs (all optional; sensible defaults or dynamic resolution):

* ``stage``            — ``dev`` (default) / ``staging`` / ``prod``.
* ``account``          — 12-digit AWS account ID.  If omitted, resolves from
                         ``CDK_DEFAULT_ACCOUNT`` env var (populated by the CDK
                         CLI when the user has AWS credentials configured).
* ``region``           — AWS region (e.g. ``us-east-1``).  If omitted, resolves
                         from ``CDK_DEFAULT_REGION`` / ``AWS_REGION`` /
                         ``AWS_DEFAULT_REGION`` env vars, or the active
                         boto3 session.
* ``alarm_email``      — email address for the SNS CloudWatch alarms topic.
                         Optional; if unset the topic exists but has no
                         subscribers.
* ``rds_min_capacity`` — Aurora Serverless v2 min ACU (default 0.5).
* ``rds_max_capacity`` — Aurora Serverless v2 max ACU (default 2 for dev, 8 for prod).
* ``bedrock_enabled``  — ``true`` to grant Fargate task role Bedrock invoke.
* ``hosted_zone_id``   — Route 53 hosted zone ID; if set with ``domain_name``,
                         the ALB gets an ACM cert via DNS validation.
* ``domain_name``      — apex or subdomain to use with ``hosted_zone_id``.
* ``acm_cert_arn``     — pre-issued ACM cert ARN to attach to the ALB HTTPS
                         listener.  Mutually exclusive with the hosted-zone flow.
* ``include_dashboard``— ``true`` (default) to deploy the Streamlit dashboard
                         service.  Set to ``false`` to save ~ $20/mo in dev.
* ``include_pipeline`` — ``true`` to deploy the optional
                         :class:`~infra.stacks.pipeline_stack.PipelineStack`.
* ``github_owner`` / ``github_repo`` / ``github_branch`` / ``github_connection_arn``
  — required if ``include_pipeline=true``.
* ``external_secrets_arn`` — pre-existing Secrets Manager ARN for external
                         API keys.  If unset a new empty secret is created.

Usage
-----
::

    cdk synth  --context stage=dev
    cdk deploy --context stage=dev --require-approval broadening
    cdk deploy --context stage=prod --context alarm_email=ops@example.com

The stack is invoked as ``python -m infra.app`` (see ``cdk.json``).
"""

from __future__ import annotations

import os
import sys
from typing import Any

import aws_cdk as cdk

# Local imports come after aws_cdk so that any environment issue surfaces
# with the friendliest error first (aws_cdk import errors are self-explanatory).
from infra.stacks.himalayan_arb_stack import HimalayanArbStack
from infra.stacks.pipeline_stack import PipelineStack


# ---------------------------------------------------------------------------
# Dynamic AWS resolution — mirrors shared.config.resolve_aws_* discipline.
# ---------------------------------------------------------------------------

_VALID_STAGES = {"dev", "staging", "prod"}


def _get_context(app: cdk.App, key: str, default: Any | None = None) -> Any | None:
    """Return context value or ``default``.  Empty strings become ``None``."""
    value = app.node.try_get_context(key)
    if value in (None, "", "None"):
        return default
    return value


def _resolve_account(app: cdk.App) -> str | None:
    """Resolve the target AWS account ID.

    Order:
        1. ``--context account=…``
        2. ``CDK_DEFAULT_ACCOUNT`` env var (set by CDK CLI when creds are configured)
        3. ``CDK_DEPLOY_ACCOUNT`` env var (set explicitly by the operator)
        4. ``None`` (env-agnostic synthesis — CloudFormation-agnostic template)
    """
    ctx = _get_context(app, "account")
    if ctx:
        return str(ctx)
    for env_var in ("CDK_DEFAULT_ACCOUNT", "CDK_DEPLOY_ACCOUNT"):
        val = os.environ.get(env_var)
        if val:
            return val
    return None


def _resolve_region(app: cdk.App) -> str | None:
    """Resolve the target AWS region.

    Order:
        1. ``--context region=…``
        2. ``CDK_DEFAULT_REGION``
        3. ``CDK_DEPLOY_REGION``
        4. ``AWS_REGION``
        5. ``AWS_DEFAULT_REGION``
        6. ``None`` (env-agnostic synth)
    """
    ctx = _get_context(app, "region")
    if ctx:
        return str(ctx)
    for env_var in (
        "CDK_DEFAULT_REGION",
        "CDK_DEPLOY_REGION",
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
    ):
        val = os.environ.get(env_var)
        if val:
            return val
    return None


def _resolve_stage(app: cdk.App) -> str:
    stage = str(_get_context(app, "stage", "dev")).lower()
    if stage not in _VALID_STAGES:
        print(
            f"[infra.app] WARNING: unknown stage {stage!r}; "
            f"expected one of {sorted(_VALID_STAGES)}.  Continuing anyway.",
            file=sys.stderr,
        )
    return stage


def _as_bool(v: Any | None, default: bool = False) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in {"1", "true", "yes", "y", "on"}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def build_app() -> cdk.App:
    """Build the CDK app.

    Kept as an importable function so unit tests can synthesise the stack
    without spawning the CDK CLI.
    """
    app = cdk.App()

    stage = _resolve_stage(app)
    account = _resolve_account(app)
    region = _resolve_region(app)

    # Environment: if either account or region is missing we still let CDK
    # synthesize an env-agnostic template — useful for unit tests / local
    # ``cdk synth`` without AWS credentials.  Deployment requires both.
    if account and region:
        env = cdk.Environment(account=account, region=region)
    else:
        env = None
        # Loud but non-fatal at synth time.
        print(
            "[infra.app] NOTE: account/region not resolved; "
            "synthesising an env-agnostic template.  Deployment requires both "
            "(set --context account=… --context region=… or export "
            "CDK_DEFAULT_ACCOUNT / CDK_DEFAULT_REGION).",
            file=sys.stderr,
        )

    stack_name = f"HimalayanArb-{stage}"

    # LLM provider selection for the deployed containers. Passing
    # ``-c llm_provider=bedrock`` both injects the runtime env AND implies the
    # Bedrock IAM grant (so the operator doesn't have to also set
    # bedrock_enabled). An explicit ``-c bedrock_enabled=true`` still works on
    # its own (e.g. to grant IAM ahead of wiring the env).
    llm_provider = _get_context(app, "llm_provider")
    bedrock_enabled = _as_bool(_get_context(app, "bedrock_enabled"), default=False) or (
        str(llm_provider).lower() == "bedrock"
    )

    workload = HimalayanArbStack(
        app,
        stack_name,
        env=env,
        stage=stage,
        alarm_email=_get_context(app, "alarm_email"),
        rds_min_capacity=float(_get_context(app, "rds_min_capacity", 0.5)),
        rds_max_capacity=float(
            _get_context(app, "rds_max_capacity", 8.0 if stage == "prod" else 2.0)
        ),
        bedrock_enabled=bedrock_enabled,
        llm_provider=llm_provider,
        bedrock_model_id=_get_context(app, "bedrock_model_id"),
        bedrock_provider=_get_context(app, "bedrock_provider"),
        bedrock_model_label=_get_context(app, "bedrock_model_label"),
        bedrock_structured_output_method=_get_context(
            app, "bedrock_structured_output_method"
        ),
        # First deploy uses 0 (ECR is empty, so no image to pull); push images,
        # then redeploy at the default 1 to bring the services up.
        service_desired_count=int(_get_context(app, "service_desired_count", 1)),
        hosted_zone_id=_get_context(app, "hosted_zone_id"),
        domain_name=_get_context(app, "domain_name"),
        acm_cert_arn=_get_context(app, "acm_cert_arn"),
        include_dashboard=_as_bool(
            _get_context(app, "include_dashboard"), default=True
        ),
        external_secrets_arn=_get_context(app, "external_secrets_arn"),
        description=(
            "himalayan-arb workload stack — networking, RDS, S3, Fargate, "
            "EventBridge schedules, CloudWatch alarms."
        ),
    )

    if _as_bool(_get_context(app, "include_pipeline"), default=False):
        PipelineStack(
            app,
            f"HimalayanArb-Pipeline-{stage}",
            env=env,
            stage=stage,
            github_owner=_get_context(app, "github_owner"),
            github_repo=_get_context(app, "github_repo"),
            github_branch=_get_context(app, "github_branch", "main"),
            github_connection_arn=_get_context(app, "github_connection_arn"),
            workload_stack_name=stack_name,
            description=(
                "himalayan-arb CI/CD pipeline (CodePipeline + CodeBuild + CDK deploy)."
            ),
        )

    # Universal tags — every resource gets these three tags (task discipline).
    cdk.Tags.of(app).add("Project", "himalayan-arb")
    cdk.Tags.of(app).add("Stage", stage)
    cdk.Tags.of(app).add("ManagedBy", "CDK")

    _ = workload  # silence unused-variable for linters that don't see side effects
    return app


def main() -> None:
    build_app().synth()


if __name__ == "__main__":
    main()
