"""Main himalayan-arb workload stack.

Provisions the full runtime for one stage (dev/staging/prod):

* Networking — VPC with 2 AZs, one public + one private-with-egress subnet per AZ,
  one NAT gateway (cost profile).
* Data — RDS Aurora Serverless v2 Postgres 16 + 3 S3 buckets (raw snapshots,
  backtest reports, artifacts).
* Compute — ECS Fargate cluster; worker task + backend service + optional
  dashboard service; ECR repos for worker/backend/dashboard images.
* ALB — HTTPS if an ACM cert / hosted zone is provided; HTTP-only for dev.
* Scheduling — 8 EventBridge cron / rate rules, each triggering the worker
  task with a stage-scoped command.
* Secrets — RDS credentials + external API keys (imported by ARN if provided,
  else empty JSON secret created for the operator to populate).
* Observability — CloudWatch log groups + 3 alarms + SNS topic.
* IAM — least-privilege Fargate task role.

**Discipline (D-14):** no hardcoded account IDs, no hardcoded regions, no
hardcoded ARNs.  Everything resolves at synth time from stack context (which
in turn resolves from env / context / boto3 session in :mod:`infra.app`).
Every logical ID is prefixed with the stage name.
"""

from __future__ import annotations

from typing import Any

from aws_cdk import (
    Aws,
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_elasticloadbalancingv2 as elbv2
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_secretsmanager as secrets
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as sns_subs
from constructs import Construct


# ---------------------------------------------------------------------------
# EventBridge schedule catalogue.
# Keeping this as data (not code) makes it trivially reviewable / testable.
# Every rule fires the worker Fargate task with a task-specific command.
# ---------------------------------------------------------------------------

# Each tuple: (id_suffix, schedule_expression, worker_command).
# ``schedule_expression`` uses CloudWatch Events cron/rate syntax exactly as
# accepted by :class:`events.Schedule.expression`.
_SCHEDULE_RULES: list[tuple[str, str, list[str]]] = [
    (
        "SpicesBoardDaily",
        "cron(0 3 * * ? *)",  # 03:00 UTC ≈ 08:45 AM IST
        ["--task", "ingest", "--source", "spices_board"],
    ),
    (
        "AgmarknetDaily",
        "cron(30 3 * * ? *)",
        ["--task", "ingest", "--source", "agmarknet"],
    ),
    (
        "KathmanduPostHourly",
        "rate(1 hour)",
        ["--task", "ingest", "--source", "kathmandu_post"],
    ),
    (
        "KalimatiDaily",
        "cron(0 5 * * ? *)",
        ["--task", "ingest", "--source", "kalimati"],
    ),
    (
        "ReconciliationHourly",
        "rate(1 hour)",
        ["--task", "reconcile"],
    ),
    (
        "ForecastRun",
        "cron(0 5,17 * * ? *)",  # twice daily
        ["--task", "forecast"],
    ),
    (
        "AlertCycle",
        "rate(15 minutes)",
        ["--task", "alerts"],
    ),
    (
        "BacktestWeekly",
        "cron(0 6 ? * SUN *)",
        ["--task", "backtest"],
    ),
]


class HimalayanArbStack(Stack):
    """Stage-scoped himalayan-arb workload stack.

    Parameters
    ----------
    scope, id : passed straight to :class:`Stack`.
    stage :
        ``dev`` / ``staging`` / ``prod``.  Used for logical ID prefixing and
        embedded in every user-visible resource name.
    alarm_email :
        Optional email for the SNS alarms topic.  If unset the topic is
        created without subscribers (operator can subscribe later via the
        console or a follow-up ``cdk deploy``).
    rds_min_capacity, rds_max_capacity :
        Aurora Serverless v2 capacity range in ACUs.  Defaults are set by
        the caller in :mod:`infra.app` (0.5–2.0 for dev, 0.5–8.0 for prod).
    bedrock_enabled :
        Grant Fargate task role ``bedrock:InvokeModel*`` on ``*``.
    hosted_zone_id, domain_name :
        If both are provided, an ACM cert is created (DNS-validated) and the
        ALB gets an HTTPS listener.  Otherwise the ALB is HTTP-only (dev).
    acm_cert_arn :
        Alternative to the hosted-zone flow: attach a pre-existing ACM cert.
    include_dashboard :
        Whether to deploy the optional Streamlit dashboard service (default
        ``True``).
    external_secrets_arn :
        If provided, the external-API-keys secret is imported by ARN and
        merely referenced.  Otherwise a fresh empty secret is created for
        the operator to populate.
    """

    def __init__(  # noqa: PLR0913 - stack-level constructor, explicit is best
        self,
        scope: Construct,
        id: str,  # noqa: A002 - CDK convention
        *,
        stage: str,
        alarm_email: str | None = None,
        rds_min_capacity: float = 0.5,
        rds_max_capacity: float = 2.0,
        bedrock_enabled: bool = False,
        llm_provider: str | None = None,
        bedrock_model_id: str | None = None,
        bedrock_provider: str | None = None,
        bedrock_model_label: str | None = None,
        bedrock_structured_output_method: str | None = None,
        service_desired_count: int = 1,
        hosted_zone_id: str | None = None,
        domain_name: str | None = None,
        acm_cert_arn: str | None = None,
        include_dashboard: bool = True,
        external_secrets_arn: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        self.stage = stage.lower()
        prefix = self.stage.capitalize()  # for logical IDs, PascalCase
        name_prefix = f"himalayan-{self.stage}"

        # Aws.ACCOUNT_ID / Aws.REGION are CloudFormation intrinsic refs — they
        # resolve at deploy time, not synth time.  We NEVER interpolate raw
        # os.environ values into resource names.
        bucket_stem = f"{Aws.ACCOUNT_ID}-{Aws.REGION}-{self.stage}-himalayan"

        # -----------------------------------------------------------------
        # 1. Networking — VPC with 2 AZs, one NAT gateway.
        # -----------------------------------------------------------------
        vpc = ec2.Vpc(
            self,
            f"{prefix}Vpc",
            vpc_name=f"{name_prefix}-vpc",
            max_azs=2,
            nat_gateways=1,  # cost profile — single NAT per stage
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="private-egress",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
            ],
        )
        self.vpc = vpc

        # -----------------------------------------------------------------
        # 2. Data — S3 buckets (versioned + lifecycle).
        # -----------------------------------------------------------------
        raw_snapshots_bucket = s3.Bucket(
            self,
            f"{prefix}RawSnapshotsBucket",
            bucket_name=f"{bucket_stem}-raw-snapshots",
            versioned=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=self._removal_policy(),
            auto_delete_objects=self.stage != "prod",
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="RawSnapshotsIALifecycle",
                    enabled=True,
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INFREQUENT_ACCESS,
                            transition_after=Duration.days(30),
                        )
                    ],
                    expiration=Duration.days(365),
                    noncurrent_version_expiration=Duration.days(90),
                )
            ],
        )
        backtest_reports_bucket = s3.Bucket(
            self,
            f"{prefix}BacktestReportsBucket",
            bucket_name=f"{bucket_stem}-backtest-reports",
            versioned=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=self._removal_policy(),
            auto_delete_objects=self.stage != "prod",
        )
        artifacts_bucket = s3.Bucket(
            self,
            f"{prefix}ArtifactsBucket",
            bucket_name=f"{bucket_stem}-artifacts",
            versioned=False,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=self._removal_policy(),
            auto_delete_objects=self.stage != "prod",
        )
        self.raw_snapshots_bucket = raw_snapshots_bucket
        self.backtest_reports_bucket = backtest_reports_bucket
        self.artifacts_bucket = artifacts_bucket

        # -----------------------------------------------------------------
        # 3. Secrets — RDS creds + external API keys.
        # -----------------------------------------------------------------
        rds_secret_name = f"{name_prefix}-rds-credentials"
        rds_credentials = rds.Credentials.from_generated_secret(
            username="himalayan",
            secret_name=rds_secret_name,
        )

        # External keys secret:
        #   * If the caller provided ``external_secrets_arn`` we import it
        #     (no new secret created, no accidental duplicate rotations).
        #   * Otherwise we create an empty JSON secret with a stable name;
        #     the operator populates it out-of-band (see DEPLOY.md).
        external_secret_name = f"{name_prefix}-external-keys"
        if external_secrets_arn:
            external_secret = secrets.Secret.from_secret_complete_arn(
                self,
                f"{prefix}ExternalKeysSecret",
                secret_complete_arn=external_secrets_arn,
            )
        else:
            external_secret = secrets.Secret(
                self,
                f"{prefix}ExternalKeysSecret",
                secret_name=external_secret_name,
                description=(
                    "External API keys (ANTHROPIC_API_KEY, AGMARKNET_API_KEY, "
                    "TELEGRAM_BOT_TOKEN, SLACK_WEBHOOK_URL). Populate via "
                    "`aws secretsmanager put-secret-value` — see DEPLOY.md."
                ),
                secret_object_value={
                    # Empty placeholder JSON so the secret has valid content
                    # from day one; each field is a stub for the operator.
                    "ANTHROPIC_API_KEY": self._empty_secret_field(),
                    "AGMARKNET_API_KEY": self._empty_secret_field(),
                    "TELEGRAM_BOT_TOKEN": self._empty_secret_field(),
                    "SLACK_WEBHOOK_URL": self._empty_secret_field(),
                },
            )
        self.external_secret = external_secret

        # -----------------------------------------------------------------
        # 4. Data — RDS Aurora Serverless v2 Postgres 16 (private).
        # -----------------------------------------------------------------
        db_security_group = ec2.SecurityGroup(
            self,
            f"{prefix}RdsSg",
            vpc=vpc,
            description=f"{name_prefix} RDS ingress (Fargate task SG only)",
            allow_all_outbound=False,
        )

        rds_cluster = rds.DatabaseCluster(
            self,
            f"{prefix}RdsCluster",
            engine=rds.DatabaseClusterEngine.aurora_postgres(
                # 16.4 was retired in us-east-1; use a currently-available 16.x.
                # ``.of()`` avoids depending on the CDK enum having this minor.
                version=rds.AuroraPostgresEngineVersion.of("16.8", "16")
            ),
            credentials=rds_credentials,
            default_database_name="himalayan",
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
            ),
            security_groups=[db_security_group],
            serverless_v2_min_capacity=rds_min_capacity,
            serverless_v2_max_capacity=rds_max_capacity,
            writer=rds.ClusterInstance.serverless_v2(
                f"{prefix}RdsWriter",
                publicly_accessible=False,
            ),
            iam_authentication=True,
            storage_encrypted=True,
            backup=rds.BackupProps(
                retention=Duration.days(7 if self.stage != "prod" else 30),
            ),
            deletion_protection=self.stage == "prod",
            removal_policy=self._removal_policy(),
            cluster_identifier=f"{name_prefix}-aurora",
        )
        self.rds_cluster = rds_cluster

        # -----------------------------------------------------------------
        # 5. Compute — ECR + ECS cluster + Fargate task role.
        # -----------------------------------------------------------------
        worker_repo = ecr.Repository(
            self,
            f"{prefix}WorkerRepo",
            repository_name=f"{name_prefix}-worker",
            image_scan_on_push=True,
            image_tag_mutability=ecr.TagMutability.MUTABLE,
            removal_policy=self._removal_policy(),
            empty_on_delete=self.stage != "prod",
            lifecycle_rules=[
                ecr.LifecycleRule(
                    description="Retain last 20 images",
                    max_image_count=20,
                    rule_priority=1,
                    tag_status=ecr.TagStatus.ANY,
                )
            ],
        )
        backend_repo = ecr.Repository(
            self,
            f"{prefix}BackendRepo",
            repository_name=f"{name_prefix}-backend",
            image_scan_on_push=True,
            image_tag_mutability=ecr.TagMutability.MUTABLE,
            removal_policy=self._removal_policy(),
            empty_on_delete=self.stage != "prod",
            lifecycle_rules=[
                ecr.LifecycleRule(
                    description="Retain last 20 images",
                    max_image_count=20,
                    rule_priority=1,
                    tag_status=ecr.TagStatus.ANY,
                )
            ],
        )
        dashboard_repo: ecr.Repository | None = None
        if include_dashboard:
            dashboard_repo = ecr.Repository(
                self,
                f"{prefix}DashboardRepo",
                repository_name=f"{name_prefix}-dashboard",
                image_scan_on_push=True,
                image_tag_mutability=ecr.TagMutability.MUTABLE,
                removal_policy=self._removal_policy(),
                empty_on_delete=self.stage != "prod",
                lifecycle_rules=[
                    ecr.LifecycleRule(
                        description="Retain last 20 images",
                        max_image_count=20,
                        rule_priority=1,
                        tag_status=ecr.TagStatus.ANY,
                    )
                ],
            )
        self.worker_repo = worker_repo
        self.backend_repo = backend_repo
        self.dashboard_repo = dashboard_repo

        cluster = ecs.Cluster(
            self,
            f"{prefix}Cluster",
            vpc=vpc,
            cluster_name=f"{name_prefix}-cluster",
            container_insights=True,
        )
        self.cluster = cluster

        # Fargate task role — LEAST PRIVILEGE.
        task_role = iam.Role(
            self,
            f"{prefix}FargateTaskRole",
            role_name=f"{name_prefix}-fargate-task-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            description=(
                "Least-privilege role for the himalayan-arb Fargate tasks. "
                "Grants: RDS IAM connect + Secrets get on OUR two secrets + "
                "S3 read/write on OUR three buckets + Bedrock invoke (opt-in)."
            ),
        )

        # RDS credentials get (secret is created by rds.Credentials so we
        # reach into the secret it exposes rather than re-declaring one).
        rds_cluster.secret.grant_read(task_role) if rds_cluster.secret else None

        # External-keys secret get.
        external_secret.grant_read(task_role)

        # RDS IAM auth on THIS cluster only (scoped resource ARN).
        task_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["rds-db:connect"],
                resources=[
                    # rds-db resource ARN uses the cluster's DbiResourceId.
                    # Aws.PARTITION / Aws.ACCOUNT_ID / Aws.REGION are CFN
                    # intrinsic refs — resolved at deploy, not hardcoded.
                    (
                        f"arn:{Aws.PARTITION}:rds-db:{Aws.REGION}:"
                        f"{Aws.ACCOUNT_ID}:dbuser:"
                        f"{rds_cluster.cluster_resource_identifier}/himalayan"
                    )
                ],
            )
        )

        # S3 read/write only on OUR three buckets.
        raw_snapshots_bucket.grant_read_write(task_role)
        backtest_reports_bucket.grant_read_write(task_role)
        artifacts_bucket.grant_read_write(task_role)

        # CloudWatch Logs (create + write).
        task_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                    "logs:DescribeLogStreams",
                ],
                resources=[
                    f"arn:{Aws.PARTITION}:logs:{Aws.REGION}:{Aws.ACCOUNT_ID}:"
                    f"log-group:/himalayan/{self.stage}/*"
                ],
            )
        )

        # Optional Bedrock invoke.  Left un-scoped to individual model ARNs
        # by design — the operator opts in explicitly with the context flag.
        #
        # Covers three resource types, because invoking a model through an
        # *application inference profile* (how the non-Claude backend, e.g.
        # Mistral Large 3, is reached) requires InvokeModel on BOTH the profile
        # ARN and the underlying foundation-model ARNs it routes to — and those
        # can be cross-region, hence the ``*`` region on foundation-model /
        # inference-profile.  GetInferenceProfile lets the client resolve the
        # profile's routing.
        if bedrock_enabled:
            task_role.add_to_policy(
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=[
                        "bedrock:InvokeModel",
                        "bedrock:InvokeModelWithResponseStream",
                        "bedrock:GetInferenceProfile",
                    ],
                    resources=[
                        f"arn:{Aws.PARTITION}:bedrock:*::foundation-model/*",
                        f"arn:{Aws.PARTITION}:bedrock:{Aws.REGION}:"
                        f"{Aws.ACCOUNT_ID}:application-inference-profile/*",
                        f"arn:{Aws.PARTITION}:bedrock:*:"
                        f"{Aws.ACCOUNT_ID}:inference-profile/*",
                    ],
                )
            )

        self.task_role = task_role

        # Task execution role — standard managed policy for image pulls +
        # logs.  Task role above is scoped to the app itself.
        execution_role = iam.Role(
            self,
            f"{prefix}FargateExecutionRole",
            role_name=f"{name_prefix}-fargate-execution-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonECSTaskExecutionRolePolicy"
                ),
            ],
        )
        # Execution role also needs to read the ECR image + fetch secrets
        # for container env vars at task start.
        rds_cluster.secret.grant_read(execution_role) if rds_cluster.secret else None
        external_secret.grant_read(execution_role)

        # SG for Fargate services — inherits VPC default egress; ingress
        # limited to what the ALB permits.
        fargate_sg = ec2.SecurityGroup(
            self,
            f"{prefix}FargateSg",
            vpc=vpc,
            description=f"{name_prefix} Fargate services SG",
            allow_all_outbound=True,
        )

        # Now that we have the Fargate SG we can wire RDS ingress.
        db_security_group.add_ingress_rule(
            peer=fargate_sg,
            connection=ec2.Port.tcp(5432),
            description="Fargate to Aurora Postgres",
        )

        # -----------------------------------------------------------------
        # 6. Common env / secrets for tasks.
        # -----------------------------------------------------------------
        log_retention = (
            logs.RetentionDays.THREE_MONTHS
            if self.stage == "prod"
            else logs.RetentionDays.ONE_MONTH
        )
        log_group = logs.LogGroup(
            self,
            f"{prefix}LogGroup",
            log_group_name=f"/himalayan/{self.stage}/services",
            retention=log_retention,
            removal_policy=self._removal_policy(),
        )
        self.log_group = log_group

        common_env: dict[str, str] = {
            "STAGE": self.stage,
            "ENVIRONMENT": self.stage,
            "AWS_REGION": Aws.REGION,
            "S3_RAW_SNAPSHOTS_BUCKET": raw_snapshots_bucket.bucket_name,
            "S3_BACKTEST_REPORTS_BUCKET": backtest_reports_bucket.bucket_name,
            "S3_ARTIFACTS_BUCKET": artifacts_bucket.bucket_name,
            "RDS_CLUSTER_ENDPOINT": rds_cluster.cluster_endpoint.hostname,
            "RDS_PORT": str(rds_cluster.cluster_endpoint.port),
            "RDS_DATABASE": "himalayan",
            "EXTERNAL_KEYS_SECRET_ARN": external_secret.secret_arn,
        }
        # LLM provider wiring — without this the containers fall back to the
        # mock client (get_llm_client sees no provider/key). These are
        # non-secret identifiers (the inference-profile ARN is account-internal),
        # so they ride in env, not Secrets Manager. Injected only when the
        # operator selects a provider via context.
        if llm_provider:
            common_env["LLM_PROVIDER"] = llm_provider
        if bedrock_model_id:
            common_env["BEDROCK_MODEL_ID"] = bedrock_model_id
        if bedrock_provider:
            common_env["BEDROCK_PROVIDER"] = bedrock_provider
        if bedrock_model_label:
            common_env["BEDROCK_MODEL_LABEL"] = bedrock_model_label
        if bedrock_structured_output_method:
            common_env["BEDROCK_STRUCTURED_OUTPUT_METHOD"] = (
                bedrock_structured_output_method
            )

        common_secrets: dict[str, ecs.Secret] = {}
        if rds_cluster.secret is not None:
            # Individual fields → env vars the app reads to assemble the
            # postgresql+psycopg:// URL (shared.config assembles DB_URL from
            # these). The whole-JSON secret is kept for any future consumer.
            common_secrets["RDS_USERNAME"] = ecs.Secret.from_secrets_manager(
                rds_cluster.secret, "username"
            )
            common_secrets["RDS_PASSWORD"] = ecs.Secret.from_secrets_manager(
                rds_cluster.secret, "password"
            )
            common_secrets["RDS_CREDENTIALS_JSON"] = ecs.Secret.from_secrets_manager(
                rds_cluster.secret
            )

        # -----------------------------------------------------------------
        # 7. Worker task definition (scheduled by EventBridge, not a service).
        # -----------------------------------------------------------------
        worker_task_def = ecs.FargateTaskDefinition(
            self,
            f"{prefix}WorkerTaskDef",
            family=f"{name_prefix}-worker",
            cpu=512,  # 0.5 vCPU
            memory_limit_mib=1024,
            task_role=task_role,
            execution_role=execution_role,
        )
        worker_task_def.add_container(
            f"{prefix}WorkerContainer",
            container_name="worker",
            image=ecs.ContainerImage.from_ecr_repository(worker_repo, tag="latest"),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="worker",
                log_group=log_group,
            ),
            environment=common_env,
            secrets=common_secrets,
            essential=True,
            # No command here — each EventBridge rule overrides with --task ...
            command=["--task", "scheduler"],
        )
        self.worker_task_def = worker_task_def

        # -----------------------------------------------------------------
        # 8. Backend service — FastAPI behind ALB.
        # -----------------------------------------------------------------
        backend_task_def = ecs.FargateTaskDefinition(
            self,
            f"{prefix}BackendTaskDef",
            family=f"{name_prefix}-backend",
            cpu=512,
            memory_limit_mib=1024,
            task_role=task_role,
            execution_role=execution_role,
        )
        backend_container = backend_task_def.add_container(
            f"{prefix}BackendContainer",
            container_name="backend",
            image=ecs.ContainerImage.from_ecr_repository(backend_repo, tag="latest"),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="backend",
                log_group=log_group,
            ),
            environment=common_env,
            secrets=common_secrets,
            essential=True,
        )
        backend_container.add_port_mappings(
            ecs.PortMapping(container_port=8000, protocol=ecs.Protocol.TCP)
        )

        backend_service = ecs.FargateService(
            self,
            f"{prefix}BackendService",
            service_name=f"{name_prefix}-backend",
            cluster=cluster,
            task_definition=backend_task_def,
            desired_count=service_desired_count,
            assign_public_ip=False,
            vpc_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
            ),
            security_groups=[fargate_sg],
            enable_execute_command=True,  # allows `aws ecs execute-command` for migrations
        )
        self.backend_service = backend_service

        # -----------------------------------------------------------------
        # 9. Optional dashboard service — Streamlit.
        # -----------------------------------------------------------------
        dashboard_service: ecs.FargateService | None = None
        if include_dashboard and dashboard_repo is not None:
            dashboard_task_def = ecs.FargateTaskDefinition(
                self,
                f"{prefix}DashboardTaskDef",
                family=f"{name_prefix}-dashboard",
                cpu=512,
                memory_limit_mib=1024,
                task_role=task_role,
                execution_role=execution_role,
            )
            dashboard_container = dashboard_task_def.add_container(
                f"{prefix}DashboardContainer",
                container_name="dashboard",
                image=ecs.ContainerImage.from_ecr_repository(
                    dashboard_repo, tag="latest"
                ),
                logging=ecs.LogDrivers.aws_logs(
                    stream_prefix="dashboard",
                    log_group=log_group,
                ),
                environment=common_env,
                secrets=common_secrets,
                essential=True,
            )
            dashboard_container.add_port_mappings(
                ecs.PortMapping(container_port=8501, protocol=ecs.Protocol.TCP)
            )
            dashboard_service = ecs.FargateService(
                self,
                f"{prefix}DashboardService",
                service_name=f"{name_prefix}-dashboard",
                cluster=cluster,
                task_definition=dashboard_task_def,
                desired_count=service_desired_count,
                assign_public_ip=False,
                vpc_subnets=ec2.SubnetSelection(
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
                ),
                security_groups=[fargate_sg],
            )
        self.dashboard_service = dashboard_service

        # -----------------------------------------------------------------
        # 10. ALB — HTTP by default, HTTPS if cert available.
        # -----------------------------------------------------------------
        alb = elbv2.ApplicationLoadBalancer(
            self,
            f"{prefix}Alb",
            vpc=vpc,
            internet_facing=True,
            load_balancer_name=f"{name_prefix}-alb",
        )
        self.alb = alb

        # Resolve ACM cert if any of the two flows produced one.
        certificate: acm.ICertificate | None = None
        if acm_cert_arn:
            certificate = acm.Certificate.from_certificate_arn(
                self, f"{prefix}AlbCert", certificate_arn=acm_cert_arn
            )
        elif hosted_zone_id and domain_name:
            zone = route53.HostedZone.from_hosted_zone_attributes(
                self,
                f"{prefix}HostedZone",
                hosted_zone_id=hosted_zone_id,
                zone_name=domain_name,
            )
            certificate = acm.Certificate(
                self,
                f"{prefix}AlbCertIssued",
                domain_name=domain_name,
                validation=acm.CertificateValidation.from_dns(zone),
            )

        # Backend target group — /health.
        backend_tg = elbv2.ApplicationTargetGroup(
            self,
            f"{prefix}BackendTg",
            vpc=vpc,
            port=8000,
            protocol=elbv2.ApplicationProtocol.HTTP,
            target_type=elbv2.TargetType.IP,
            health_check=elbv2.HealthCheck(
                path="/health",
                healthy_http_codes="200",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
        )
        backend_tg.add_target(
            backend_service.load_balancer_target(
                container_name="backend", container_port=8000
            )
        )

        listener_port = 443 if certificate else 80
        listener_protocol = (
            elbv2.ApplicationProtocol.HTTPS if certificate else elbv2.ApplicationProtocol.HTTP
        )
        listener_kwargs: dict[str, Any] = {
            "port": listener_port,
            "protocol": listener_protocol,
            "default_target_groups": [backend_tg],
            "open": True,
        }
        if certificate:
            listener_kwargs["certificates"] = [certificate]

        listener = alb.add_listener(f"{prefix}AlbListener", **listener_kwargs)
        self.alb_listener = listener

        # If dashboard is deployed, route /dashboard* to it.
        if dashboard_service is not None:
            dashboard_tg = elbv2.ApplicationTargetGroup(
                self,
                f"{prefix}DashboardTg",
                vpc=vpc,
                port=8501,
                protocol=elbv2.ApplicationProtocol.HTTP,
                target_type=elbv2.TargetType.IP,
                health_check=elbv2.HealthCheck(
                    path="/",
                    healthy_http_codes="200-499",  # streamlit doesn't expose /health
                    interval=Duration.seconds(30),
                    timeout=Duration.seconds(5),
                ),
            )
            dashboard_tg.add_target(
                dashboard_service.load_balancer_target(
                    container_name="dashboard", container_port=8501
                )
            )
            listener.add_action(
                f"{prefix}DashboardRoute",
                priority=10,
                conditions=[elbv2.ListenerCondition.path_patterns(["/dashboard*"])],
                action=elbv2.ListenerAction.forward([dashboard_tg]),
            )

        # ALB SG rule → Fargate SG (backend + optional dashboard).
        fargate_sg.add_ingress_rule(
            peer=alb.connections.security_groups[0],
            connection=ec2.Port.tcp(8000),
            description="ALB to backend",
        )
        if dashboard_service is not None:
            fargate_sg.add_ingress_rule(
                peer=alb.connections.security_groups[0],
                connection=ec2.Port.tcp(8501),
                description="ALB to dashboard",
            )

        # -----------------------------------------------------------------
        # 11. EventBridge — one rule per scheduled task.
        # -----------------------------------------------------------------
        self.schedule_rules: dict[str, events.Rule] = {}
        for id_suffix, schedule_expr, command in _SCHEDULE_RULES:
            rule = events.Rule(
                self,
                f"{prefix}Rule{id_suffix}",
                rule_name=f"{name_prefix}-{id_suffix.lower()}",
                schedule=events.Schedule.expression(schedule_expr),
                description=f"{name_prefix} {id_suffix} - worker {' '.join(command)}",
            )
            rule.add_target(
                targets.EcsTask(
                    cluster=cluster,
                    task_definition=worker_task_def,
                    subnet_selection=ec2.SubnetSelection(
                        subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
                    ),
                    security_groups=[fargate_sg],
                    assign_public_ip=False,
                    container_overrides=[
                        targets.ContainerOverride(
                            container_name="worker",
                            command=command,
                        )
                    ],
                )
            )
            self.schedule_rules[id_suffix] = rule

        # -----------------------------------------------------------------
        # 12. Observability — SNS topic + 3 alarms.
        # -----------------------------------------------------------------
        alarm_topic = sns.Topic(
            self,
            f"{prefix}AlarmTopic",
            topic_name=f"{name_prefix}-alarms",
            display_name=f"himalayan-arb {self.stage} alarms",
        )
        if alarm_email:
            alarm_topic.add_subscription(sns_subs.EmailSubscription(alarm_email))
        self.alarm_topic = alarm_topic

        # Aurora Serverless v2 CPU alarm.
        rds_cpu_alarm = cw.Alarm(
            self,
            f"{prefix}RdsCpuAlarm",
            alarm_name=f"{name_prefix}-rds-cpu-high",
            metric=rds_cluster.metric_cpu_utilization(
                period=Duration.minutes(1),
                statistic="Average",
            ),
            threshold=80,
            evaluation_periods=5,
            datapoints_to_alarm=5,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            alarm_description="Aurora CPU > 80% for 5 consecutive minutes.",
        )
        rds_cpu_alarm.add_alarm_action(cw_actions.SnsAction(alarm_topic))

        # Fargate worker failure alarm — counts stopped tasks with non-zero exit.
        # ``CPUUtilization`` isn't a failure signal, so we use a metric
        # filter on the log group for lines matching ``scheduler.source_run_failed``.
        worker_failure_filter = logs.MetricFilter(
            self,
            f"{prefix}WorkerFailureFilter",
            log_group=log_group,
            metric_name="WorkerTaskFailures",
            metric_namespace=f"himalayan/{self.stage}",
            filter_pattern=logs.FilterPattern.any_term(
                "source_run_failed", "ERROR", '"status":"failed"'
            ),
            metric_value="1",
            default_value=0,
        )
        worker_failure_alarm = cw.Alarm(
            self,
            f"{prefix}WorkerFailureAlarm",
            alarm_name=f"{name_prefix}-worker-task-failures",
            metric=worker_failure_filter.metric(
                statistic="Sum",
                period=Duration.minutes(15),
            ),
            threshold=3,
            evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            alarm_description="More than 3 worker task failures in 15 minutes.",
        )
        worker_failure_alarm.add_alarm_action(cw_actions.SnsAction(alarm_topic))

        # ALB 5xx alarm.
        alb_5xx_alarm = cw.Alarm(
            self,
            f"{prefix}Alb5xxAlarm",
            alarm_name=f"{name_prefix}-alb-5xx",
            metric=alb.metrics.http_code_elb(
                code=elbv2.HttpCodeElb.ELB_5XX_COUNT,
                period=Duration.minutes(5),
                statistic="Sum",
            ),
            threshold=10,
            evaluation_periods=1,
            comparison_operator=cw.ComparisonOperator.GREATER_THAN_THRESHOLD,
            treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
            alarm_description="More than 10 ALB 5xx responses in 5 minutes.",
        )
        alb_5xx_alarm.add_alarm_action(cw_actions.SnsAction(alarm_topic))

        # -----------------------------------------------------------------
        # 13. Outputs — one CFN output per top-level resource.
        # -----------------------------------------------------------------
        CfnOutput(
            self, f"{prefix}VpcId", value=vpc.vpc_id,
            export_name=f"{name_prefix}-vpc-id",
        )
        CfnOutput(
            self, f"{prefix}RdsEndpoint",
            value=rds_cluster.cluster_endpoint.socket_address,
            export_name=f"{name_prefix}-rds-endpoint",
        )
        if rds_cluster.secret is not None:
            CfnOutput(
                self, f"{prefix}RdsSecretArn",
                value=rds_cluster.secret.secret_arn,
                export_name=f"{name_prefix}-rds-secret-arn",
            )
        CfnOutput(
            self, f"{prefix}ExternalSecretArn",
            value=external_secret.secret_arn,
            export_name=f"{name_prefix}-external-secret-arn",
        )
        CfnOutput(
            self, f"{prefix}AlbDnsName", value=alb.load_balancer_dns_name,
            export_name=f"{name_prefix}-alb-dns",
        )
        CfnOutput(
            self, f"{prefix}RawSnapshotsBucketName",
            value=raw_snapshots_bucket.bucket_name,
        )
        CfnOutput(
            self, f"{prefix}BacktestReportsBucketName",
            value=backtest_reports_bucket.bucket_name,
        )
        CfnOutput(
            self, f"{prefix}ArtifactsBucketName",
            value=artifacts_bucket.bucket_name,
        )
        CfnOutput(
            self, f"{prefix}ClusterName", value=cluster.cluster_name,
        )
        CfnOutput(
            self, f"{prefix}WorkerRepoUri", value=worker_repo.repository_uri,
        )
        CfnOutput(
            self, f"{prefix}BackendRepoUri", value=backend_repo.repository_uri,
        )
        if dashboard_repo is not None:
            CfnOutput(
                self, f"{prefix}DashboardRepoUri",
                value=dashboard_repo.repository_uri,
            )
        CfnOutput(
            self, f"{prefix}AlarmTopicArn", value=alarm_topic.topic_arn,
        )

    # ------------------------------------------------------------------ helpers

    def _removal_policy(self) -> RemovalPolicy:
        """Prod stays; dev / staging get destroyed with ``cdk destroy``."""
        return (
            RemovalPolicy.RETAIN if self.stage == "prod" else RemovalPolicy.DESTROY
        )

    @staticmethod
    def _empty_secret_field():
        """Return a CDK-safe empty-string SecretValue for placeholder JSON keys.

        ``secretsmanager.Secret.secret_object_value`` requires ``SecretValue``
        entries; we can't pass literal empty strings.
        """
        from aws_cdk import SecretValue

        return SecretValue.unsafe_plain_text("")


__all__ = ["HimalayanArbStack"]
