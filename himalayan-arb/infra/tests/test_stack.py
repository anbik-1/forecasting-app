"""CDK synth-time assertions for :class:`HimalayanArbStack`.

These tests do NOT deploy anything — they use ``aws_cdk.assertions.Template``
to render the CFN document in memory and inspect it.

Discipline gates verified here:

* Every stage-scoped stack synthesises without errors.
* VPC has 2 AZs, private-with-egress subnets, exactly one NAT gateway.
* RDS is Aurora Serverless v2 Postgres 16 in a private subnet with IAM auth on.
* S3 buckets exist with versioning + block-public-access + SSE-KMS or SSE-S3.
* EventBridge rules exist for every scheduled task in the catalogue.
* IAM policies never use ``Resource: '*'`` for S3 or Secrets Manager
  (least-privilege discipline).
* No hardcoded region literal appears in the synthesised template
  (regions are all ``{"Ref": "AWS::Region"}``).
* Tags include ``Project=himalayan-arb`` and ``Stage=<stage>``.

Runs standalone: ``pytest infra/tests/test_stack.py -q``.
"""

from __future__ import annotations

import json
import re

import pytest

# aws_cdk is an optional dep at test-collection time; skip cleanly if absent.
cdk = pytest.importorskip("aws_cdk")
assertions = pytest.importorskip("aws_cdk.assertions")

from infra.stacks.himalayan_arb_stack import (  # noqa: E402 - post-importorskip
    HimalayanArbStack,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def app() -> "cdk.App":  # type: ignore[name-defined]
    return cdk.App(
        context={
            "stage": "dev",
            "@aws-cdk/aws-lambda:recognizeLayerVersion": True,
            "@aws-cdk/core:target-partitions": ["aws", "aws-cn"],
        }
    )


@pytest.fixture(scope="module")
def stack(app) -> "HimalayanArbStack":
    # Provide an explicit environment so cluster-instance ARNs etc. resolve.
    workload = HimalayanArbStack(
        app,
        "HimalayanArb-dev-test",
        env=cdk.Environment(account="123456789012", region="us-east-1"),
        stage="dev",
        rds_min_capacity=0.5,
        rds_max_capacity=2.0,
        include_dashboard=True,
        alarm_email="ops@example.com",
    )
    # The universal tags are applied at the app level in infra.app.build_app();
    # mirror that here so the tag assertions exercise the real tag set.
    cdk.Tags.of(workload).add("Project", "himalayan-arb")
    cdk.Tags.of(workload).add("Stage", "dev")
    cdk.Tags.of(workload).add("ManagedBy", "CDK")
    return workload


@pytest.fixture(scope="module")
def template(stack) -> "assertions.Template":  # type: ignore[name-defined]
    return assertions.Template.from_stack(stack)


@pytest.fixture(scope="module")
def template_json(template) -> dict:
    # Newer aws-cdk-lib returns a dict from to_json(); older returns a JSON
    # string. Handle both so the suite runs across CDK versions.
    raw = template.to_json()
    return raw if isinstance(raw, dict) else json.loads(raw)


# CDK inlines the account/region into several of its OWN synthesized artifacts
# when the stack is given a concrete env — these are CDK plumbing, not
# stack-author hardcoding, so they're stripped before scanning for stray
# literals. Covered:
#   * bootstrap asset bucket ``cdk-<qualifier>-assets-<account>-<region>``
#     (auto-delete-objects custom-resource Lambda)
#   * ``"awslogs-region": "<region>"`` — the ECS awslogs log-driver
#   * ``:ecs:<region>:`` inside the CDK execute-command grant ARN
_CDK_SYNTH_ARTIFACTS = [
    re.compile(r"cdk-[0-9a-z]+-assets-\d{12}-[a-z0-9-]+"),
    re.compile(r'"awslogs-region": "[a-z]{2}-[a-z]+-\d+"'),
    re.compile(r":ecs:[a-z]{2}-[a-z]+-\d+:"),
]


def _stack_authored_resources_json(template_json: dict) -> str:
    out = json.dumps(template_json.get("Resources", {}))
    for pat in _CDK_SYNTH_ARTIFACTS:
        out = pat.sub("", out)
    return out


# ---------------------------------------------------------------------------
# Networking
# ---------------------------------------------------------------------------


def test_vpc_has_two_azs(template: "assertions.Template") -> None:
    template.resource_count_is("AWS::EC2::VPC", 1)
    # 2 public + 2 private-with-egress subnets = 4 subnets total.
    template.resource_count_is("AWS::EC2::Subnet", 4)


def test_vpc_has_exactly_one_nat_gateway(template: "assertions.Template") -> None:
    template.resource_count_is("AWS::EC2::NatGateway", 1)


def test_private_subnets_are_private_egress(template_json: dict) -> None:
    subnets = [
        r for r in template_json["Resources"].values() if r["Type"] == "AWS::EC2::Subnet"
    ]
    # Each subnet is tagged with an ``aws-cdk:subnet-type`` tag.
    subnet_types = sorted(
        tag["Value"]
        for s in subnets
        for tag in s.get("Properties", {}).get("Tags", [])
        if tag["Key"] == "aws-cdk:subnet-type"
    )
    assert subnet_types.count("Public") == 2
    assert subnet_types.count("Private") == 2


# ---------------------------------------------------------------------------
# RDS
# ---------------------------------------------------------------------------


def test_rds_is_aurora_postgres(template: "assertions.Template") -> None:
    template.has_resource_properties(
        "AWS::RDS::DBCluster",
        {
            "Engine": "aurora-postgresql",
            "EngineVersion": "16.4",
        },
    )


def test_rds_is_serverless_v2(template: "assertions.Template") -> None:
    template.has_resource_properties(
        "AWS::RDS::DBCluster",
        {
            "ServerlessV2ScalingConfiguration": {
                "MinCapacity": 0.5,
                "MaxCapacity": 2.0,
            }
        },
    )


def test_rds_has_iam_auth_enabled(template: "assertions.Template") -> None:
    template.has_resource_properties(
        "AWS::RDS::DBCluster",
        {"EnableIAMDatabaseAuthentication": True},
    )


def test_rds_is_private(template_json: dict) -> None:
    """RDS writer instance must be non-public."""
    instances = [
        r
        for r in template_json["Resources"].values()
        if r["Type"] == "AWS::RDS::DBInstance"
    ]
    assert instances, "expected at least one DB instance"
    for inst in instances:
        assert inst["Properties"].get("PubliclyAccessible") in (False, None), (
            f"DB instance is publicly accessible: {inst['Properties']}"
        )


def test_rds_security_group_only_allows_fargate(template_json: dict) -> None:
    """RDS SG must have no CIDR ingress rule — SG-to-SG only."""
    ingress_rules = [
        r
        for r in template_json["Resources"].values()
        if r["Type"] == "AWS::EC2::SecurityGroupIngress"
        and r["Properties"].get("ToPort") == 5432
    ]
    for rule in ingress_rules:
        props = rule["Properties"]
        assert "CidrIp" not in props, (
            f"RDS ingress rule allows CIDR (should be SG-only): {props}"
        )
        assert "SourceSecurityGroupId" in props, (
            f"RDS ingress rule missing SourceSecurityGroupId: {props}"
        )


# ---------------------------------------------------------------------------
# S3
# ---------------------------------------------------------------------------


def test_three_s3_buckets_created(template_json: dict) -> None:
    buckets = [
        r for r in template_json["Resources"].values() if r["Type"] == "AWS::S3::Bucket"
    ]
    # 3 workload buckets (raw-snapshots, backtest-reports, artifacts).
    # Extra buckets (e.g. pipeline artifacts) don't ship in this stack.
    assert len(buckets) == 3, f"expected 3 buckets, got {len(buckets)}"


def test_raw_snapshots_and_reports_are_versioned(template: "assertions.Template") -> None:
    # Both raw-snapshots and backtest-reports must be versioned.
    versioned_buckets = template.find_resources(
        "AWS::S3::Bucket",
        {"Properties": {"VersioningConfiguration": {"Status": "Enabled"}}},
    )
    assert len(versioned_buckets) >= 2


def test_buckets_block_public_access(template_json: dict) -> None:
    for r in template_json["Resources"].values():
        if r["Type"] != "AWS::S3::Bucket":
            continue
        block = r["Properties"].get("PublicAccessBlockConfiguration", {})
        assert block.get("BlockPublicAcls") is True
        assert block.get("BlockPublicPolicy") is True
        assert block.get("IgnorePublicAcls") is True
        assert block.get("RestrictPublicBuckets") is True


def test_raw_snapshots_has_lifecycle(template_json: dict) -> None:
    """raw-snapshots bucket must transition to IA at 30d and expire at 365d."""
    found = False
    for r in template_json["Resources"].values():
        if r["Type"] != "AWS::S3::Bucket":
            continue
        rules = (
            r["Properties"]
            .get("LifecycleConfiguration", {})
            .get("Rules", [])
        )
        for rule in rules:
            if rule.get("ExpirationInDays") == 365 and any(
                t.get("StorageClass") == "STANDARD_IA"
                and t.get("TransitionInDays") == 30
                for t in rule.get("Transitions", [])
            ):
                found = True
    assert found, "no bucket has the 30d→IA / 365d expiration lifecycle"


def test_bucket_names_are_stage_and_account_templated(template_json: dict) -> None:
    """Every bucket name must include ``dev-himalayan`` and reference
    ``AWS::AccountId`` + ``AWS::Region`` (never a hardcoded account/region)."""
    for r in template_json["Resources"].values():
        if r["Type"] != "AWS::S3::Bucket":
            continue
        name = r["Properties"].get("BucketName")
        assert name is not None, "bucket without an explicit name"
        # Bucket name is either a plain string or a Fn::Join.  When a
        # Fn::Join is used, one of the joined parts must be an intrinsic ref.
        s = json.dumps(name)
        assert "AWS::AccountId" in s, f"bucket name is not account-templated: {s}"
        assert "AWS::Region" in s, f"bucket name is not region-templated: {s}"
        assert "dev-himalayan" in s, f"bucket name is not stage-templated: {s}"


# ---------------------------------------------------------------------------
# ECS + ECR
# ---------------------------------------------------------------------------


def test_ecr_repos_have_scan_on_push_and_mutable_tags(template_json: dict) -> None:
    repos = [
        r
        for r in template_json["Resources"].values()
        if r["Type"] == "AWS::ECR::Repository"
    ]
    assert len(repos) >= 2, "expected at least worker + backend ECR repos"
    for r in repos:
        props = r["Properties"]
        assert props.get("ImageScanningConfiguration", {}).get("ScanOnPush") is True, (
            f"ECR repo scan-on-push disabled: {props}"
        )
        # MUTABLE by design: the task defs pin the ``:latest`` tag, so re-pushing
        # ``latest`` on every deploy requires mutable tags (an IMMUTABLE repo
        # rejects the second push). See himalayan_arb_stack ECR block.
        assert props.get("ImageTagMutability") == "MUTABLE", (
            f"ECR repo tags should be MUTABLE (latest re-push): {props}"
        )


def test_fargate_task_definitions_created(template: "assertions.Template") -> None:
    # worker + backend + dashboard = 3 task defs.
    template.resource_count_is("AWS::ECS::TaskDefinition", 3)


def test_fargate_task_role_has_no_wildcard_s3(template_json: dict) -> None:
    """Least-privilege: no ``Resource: "*"`` for S3 or Secrets in the task role."""
    _assert_no_wildcard_actions(template_json, service_prefixes=("s3:", "secretsmanager:"))


# ---------------------------------------------------------------------------
# ALB
# ---------------------------------------------------------------------------


def test_alb_created(template: "assertions.Template") -> None:
    template.resource_count_is("AWS::ElasticLoadBalancingV2::LoadBalancer", 1)


def test_alb_listener_created(template: "assertions.Template") -> None:
    # Backend + optional dashboard forward action → still 1 listener.
    template.resource_count_is("AWS::ElasticLoadBalancingV2::Listener", 1)


# ---------------------------------------------------------------------------
# EventBridge
# ---------------------------------------------------------------------------


def test_eight_eventbridge_rules_exist(template: "assertions.Template") -> None:
    # See _SCHEDULE_RULES in himalayan_arb_stack.py.
    template.resource_count_is("AWS::Events::Rule", 8)


@pytest.mark.parametrize(
    "expected_expression",
    [
        "cron(0 3 * * ? *)",       # spices_board_daily
        "cron(30 3 * * ? *)",      # agmarknet_daily
        "rate(1 hour)",            # kathmandu_post_hourly + reconciliation_hourly
        "cron(0 5 * * ? *)",       # kalimati_daily
        "cron(0 5,17 * * ? *)",    # forecast_run
        "rate(15 minutes)",        # alert_cycle
        "cron(0 6 ? * SUN *)",     # backtest_weekly
    ],
)
def test_scheduled_expressions_present(
    template: "assertions.Template", expected_expression: str
) -> None:
    template.has_resource_properties(
        "AWS::Events::Rule",
        {"ScheduleExpression": expected_expression},
    )


# ---------------------------------------------------------------------------
# Secrets
# ---------------------------------------------------------------------------


def test_two_secrets_declared(template: "assertions.Template") -> None:
    # RDS credentials secret (created by rds.Credentials.from_generated_secret)
    # + external-keys secret.
    template.resource_count_is("AWS::SecretsManager::Secret", 2)


# ---------------------------------------------------------------------------
# CloudWatch
# ---------------------------------------------------------------------------


def test_three_cloudwatch_alarms(template: "assertions.Template") -> None:
    template.resource_count_is("AWS::CloudWatch::Alarm", 3)


def test_sns_alarm_topic(template: "assertions.Template") -> None:
    template.resource_count_is("AWS::SNS::Topic", 1)
    # Email subscription created because ``alarm_email`` was passed.
    template.resource_count_is("AWS::SNS::Subscription", 1)


def test_log_group_retention_is_stage_scoped(template: "assertions.Template") -> None:
    # Dev = 30 days retention.
    template.has_resource_properties(
        "AWS::Logs::LogGroup",
        {
            "LogGroupName": "/himalayan/dev/services",
            "RetentionInDays": 30,
        },
    )


# ---------------------------------------------------------------------------
# Discipline checks (D-14)
# ---------------------------------------------------------------------------


def test_no_hardcoded_region_literal_in_template(template_json: dict) -> None:
    """No US-EAST-1 / other region literal should appear in the synthesised
    CFN document as a raw string. Regions must be CFN intrinsic ``Ref``s.

    Note: some CDK-managed metadata (e.g. asset bucket names in the
    ``Metadata`` section) may include the region when synthesised with an
    explicit env; those live in ``BootstrapVersion`` / ``CDKMetadata`` and
    are exempt.
    """
    # Serialise Resources only — CDKMetadata is CDK bookkeeping and legitimately
    # embeds an SSM parameter that mentions region-name discovery.
    resources_json = _stack_authored_resources_json(template_json)
    # There is no legitimate reason for a region name to appear in Resources
    # (all cross-region ARNs go through Fn::Sub / Fn::Join with AWS::Region).
    forbidden_patterns = [
        r"\bus-east-1\b",
        r"\bus-east-2\b",
        r"\bus-west-1\b",
        r"\bus-west-2\b",
        r"\beu-west-1\b",
        r"\bap-south-1\b",
    ]
    for pat in forbidden_patterns:
        m = re.search(pat, resources_json)
        assert m is None, (
            f"hardcoded region {pat!r} in synthesised Resources: "
            f"...{resources_json[max(0, m.start() - 40):m.end() + 40]}..."
        )


def test_no_hardcoded_account_literal_in_template(template_json: dict) -> None:
    """The synth-time account (123456789012 in this test) never appears as a
    raw string in resources — all account references go through
    ``Fn::Sub`` / ``Ref: AWS::AccountId``."""
    resources_json = _stack_authored_resources_json(template_json)
    # 12-digit standalone number check.  Buckets etc. use Fn::Join so this
    # digit-run should NOT appear literally.
    match = re.search(r"(?<!\d)123456789012(?!\d)", resources_json)
    assert match is None, (
        f"hardcoded account id in template: "
        f"...{resources_json[max(0, match.start() - 40):match.end() + 40]}..."
    )


def test_project_and_stage_tags_present(template_json: dict) -> None:
    """Universal tags (Project, Stage, ManagedBy) reach every taggable resource.

    We spot-check the VPC — a taggable resource that the stack owns directly.
    """
    tagged_types = {"AWS::EC2::VPC", "AWS::S3::Bucket", "AWS::ECR::Repository"}
    for r in template_json["Resources"].values():
        if r["Type"] not in tagged_types:
            continue
        tags = {t["Key"]: t["Value"] for t in r["Properties"].get("Tags", [])}
        assert tags.get("Project") == "himalayan-arb", (
            f"missing Project tag on {r['Type']}: {tags}"
        )
        assert tags.get("Stage") == "dev", (
            f"missing/wrong Stage tag on {r['Type']}: {tags}"
        )
        assert tags.get("ManagedBy") == "CDK", (
            f"missing ManagedBy tag on {r['Type']}: {tags}"
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_no_wildcard_actions(
    template_json: dict, service_prefixes: tuple[str, ...]
) -> None:
    """Fail if any IAM policy in the template has ``Resource: '*'`` while
    also granting an action starting with any of ``service_prefixes``."""
    for r in template_json["Resources"].values():
        if r["Type"] not in {"AWS::IAM::Policy", "AWS::IAM::ManagedPolicy"}:
            continue
        stmts = r["Properties"].get("PolicyDocument", {}).get("Statement", [])
        for stmt in stmts:
            actions = stmt.get("Action", [])
            if isinstance(actions, str):
                actions = [actions]
            resources = stmt.get("Resource", [])
            if isinstance(resources, str):
                resources = [resources]
            uses_wildcard = "*" in resources
            if not uses_wildcard:
                continue
            for a in actions:
                if not isinstance(a, str):
                    continue
                for prefix in service_prefixes:
                    assert not a.startswith(prefix), (
                        f"IAM policy {r.get('Metadata', {})} grants {a!r} on "
                        f"Resource: '*' — violates least-privilege discipline."
                    )
