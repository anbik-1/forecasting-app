"""Optional CI/CD pipeline stack.

Deployed only when ``--context include_pipeline=true`` is passed.

Requires the following additional context values:

* ``github_owner``         — GitHub org / user (e.g. ``anbik-1``).
* ``github_repo``          — repo name (e.g. ``AI-DLC-withKiro-``).
* ``github_branch``        — branch to track (default ``main``).
* ``github_connection_arn``— CodeStar Connections ARN for the GitHub app
                             (created ONCE per account via the console; NOT
                             created here to avoid handshake state issues).
* ``workload_stack_name``  — name of the workload stack this pipeline
                             deploys (e.g. ``HimalayanArb-dev``).

Pipeline stages
---------------
1. **Source**  — GitHub via CodeStar Connections.
2. **Build**   — CodeBuild running ``ruff check``, ``pytest -q``, and
                 ``docker build`` for worker/backend/dashboard images (pushed
                 to the workload stack's ECR repos).
3. **Deploy**  — ``cdk deploy`` against the target stage.

The build image runs on the default AL2 x86_64 image with Docker enabled.
No secrets are baked into this stack — everything sensitive flows through
Secrets Manager references at build time.
"""

from __future__ import annotations

from typing import Any

from aws_cdk import Aws, Stack
from aws_cdk import aws_codebuild as codebuild
from aws_cdk import aws_codepipeline as codepipeline
from aws_cdk import aws_codepipeline_actions as codepipeline_actions
from aws_cdk import aws_iam as iam
from aws_cdk import aws_s3 as s3
from constructs import Construct


class PipelineStack(Stack):
    """CodePipeline → CodeBuild → CDK-deploy pipeline for himalayan-arb."""

    def __init__(  # noqa: PLR0913
        self,
        scope: Construct,
        id: str,  # noqa: A002
        *,
        stage: str,
        github_owner: str | None,
        github_repo: str | None,
        github_branch: str = "main",
        github_connection_arn: str | None,
        workload_stack_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(scope, id, **kwargs)

        self.stage = stage.lower()
        prefix = self.stage.capitalize()
        name_prefix = f"himalayan-{self.stage}"

        # Validate required inputs — fail synth loudly rather than deploy
        # a half-wired pipeline.
        missing: list[str] = [
            k
            for k, v in {
                "github_owner": github_owner,
                "github_repo": github_repo,
                "github_connection_arn": github_connection_arn,
            }.items()
            if not v
        ]
        if missing:
            raise ValueError(
                "PipelineStack requires context values: "
                + ", ".join(missing)
                + " (pass via --context KEY=VALUE)."
            )

        # ------------------------------------------------------------ artifacts
        artifact_bucket = s3.Bucket(
            self,
            f"{prefix}PipelineArtifactBucket",
            bucket_name=f"{Aws.ACCOUNT_ID}-{Aws.REGION}-{self.stage}-himalayan-pipeline",
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            versioned=False,
            auto_delete_objects=True,
            removal_policy=None,  # default RETAIN in prod, DESTROY in dev via auto_delete
        )

        source_artifact = codepipeline.Artifact("SourceArtifact")
        build_artifact = codepipeline.Artifact("BuildArtifact")

        # ------------------------------------------------------------- source
        source_action = codepipeline_actions.CodeStarConnectionsSourceAction(
            action_name="GitHub",
            owner=github_owner or "",
            repo=github_repo or "",
            branch=github_branch,
            connection_arn=github_connection_arn or "",
            output=source_artifact,
            trigger_on_push=True,
        )

        # -------------------------------------------------------------- build
        build_project = codebuild.PipelineProject(
            self,
            f"{prefix}BuildProject",
            project_name=f"{name_prefix}-build",
            environment=codebuild.BuildEnvironment(
                build_image=codebuild.LinuxBuildImage.STANDARD_7_0,
                privileged=True,  # docker build
                compute_type=codebuild.ComputeType.SMALL,
            ),
            build_spec=codebuild.BuildSpec.from_object(
                {
                    "version": "0.2",
                    "phases": {
                        "install": {
                            "runtime-versions": {"python": "3.11", "nodejs": "20"},
                            "commands": [
                                "pip install --upgrade pip",
                                "pip install -e '.[dev,infra]'",
                                "npm install -g aws-cdk@2.170.0",
                            ],
                        },
                        "pre_build": {
                            "commands": [
                                "ruff check .",
                                "pytest tests/ -q --no-header --color=no",
                            ],
                        },
                        "build": {
                            "commands": [
                                # Login to ECR (region is CFN-resolved).
                                (
                                    "aws ecr get-login-password --region $AWS_DEFAULT_REGION "
                                    "| docker login --username AWS --password-stdin "
                                    "$ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com"
                                ),
                                # Build + push worker, backend, dashboard.
                                (
                                    "docker build -f worker/Dockerfile "
                                    "-t $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-worker:$CODEBUILD_RESOLVED_SOURCE_VERSION ."
                                ),
                                (
                                    "docker push $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-worker:$CODEBUILD_RESOLVED_SOURCE_VERSION"
                                ),
                                (
                                    "docker build -f backend/Dockerfile "
                                    "-t $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-backend:$CODEBUILD_RESOLVED_SOURCE_VERSION ."
                                ),
                                (
                                    "docker push $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-backend:$CODEBUILD_RESOLVED_SOURCE_VERSION"
                                ),
                                (
                                    "docker build -f dashboard/Dockerfile "
                                    "-t $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-dashboard:$CODEBUILD_RESOLVED_SOURCE_VERSION ."
                                ),
                                (
                                    "docker push $ACCOUNT_ID.dkr.ecr.$AWS_DEFAULT_REGION.amazonaws.com/"
                                    f"{name_prefix}-dashboard:$CODEBUILD_RESOLVED_SOURCE_VERSION"
                                ),
                                # Synthesize the CDK app (deploy runs in a subsequent stage).
                                f"cdk synth --context stage={self.stage}",
                            ],
                        },
                    },
                    "artifacts": {
                        "base-directory": "cdk.out",
                        "files": ["**/*"],
                    },
                    "env": {
                        "variables": {
                            "ACCOUNT_ID": Aws.ACCOUNT_ID,
                            # AWS_DEFAULT_REGION is set by CodeBuild.
                        }
                    },
                }
            ),
        )
        # Grant build project ECR push + describe on the repos we push to.
        build_project.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "ecr:GetAuthorizationToken",
                ],
                resources=["*"],
            )
        )
        build_project.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:PutImage",
                    "ecr:InitiateLayerUpload",
                    "ecr:UploadLayerPart",
                    "ecr:CompleteLayerUpload",
                    "ecr:DescribeRepositories",
                ],
                resources=[
                    f"arn:{Aws.PARTITION}:ecr:{Aws.REGION}:{Aws.ACCOUNT_ID}:repository/{name_prefix}-worker",
                    f"arn:{Aws.PARTITION}:ecr:{Aws.REGION}:{Aws.ACCOUNT_ID}:repository/{name_prefix}-backend",
                    f"arn:{Aws.PARTITION}:ecr:{Aws.REGION}:{Aws.ACCOUNT_ID}:repository/{name_prefix}-dashboard",
                ],
            )
        )

        build_action = codepipeline_actions.CodeBuildAction(
            action_name="BuildAndTest",
            project=build_project,
            input=source_artifact,
            outputs=[build_artifact],
        )

        # -------------------------------------------------------------- deploy
        deploy_project = codebuild.PipelineProject(
            self,
            f"{prefix}DeployProject",
            project_name=f"{name_prefix}-deploy",
            environment=codebuild.BuildEnvironment(
                build_image=codebuild.LinuxBuildImage.STANDARD_7_0,
                compute_type=codebuild.ComputeType.SMALL,
            ),
            build_spec=codebuild.BuildSpec.from_object(
                {
                    "version": "0.2",
                    "phases": {
                        "install": {
                            "runtime-versions": {"python": "3.11", "nodejs": "20"},
                            "commands": [
                                "pip install --upgrade pip",
                                "pip install -e '.[infra]'",
                                "npm install -g aws-cdk@2.170.0",
                            ],
                        },
                        "build": {
                            "commands": [
                                (
                                    f"cdk deploy {workload_stack_name} "
                                    f"--context stage={self.stage} "
                                    "--require-approval never --outputs-file outputs.json"
                                ),
                            ],
                        },
                    },
                    "artifacts": {
                        "files": ["outputs.json"],
                    },
                }
            ),
        )
        # Deploy job needs broad CDK permissions — use the CDK bootstrap
        # deploy role rather than granting * here.  The trust policy on the
        # bootstrap role is scoped to the CodeBuild role.
        deploy_project.add_to_role_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[
                    f"arn:{Aws.PARTITION}:iam::{Aws.ACCOUNT_ID}:role/cdk-*"
                ],
            )
        )

        deploy_action = codepipeline_actions.CodeBuildAction(
            action_name="CdkDeploy",
            project=deploy_project,
            input=source_artifact,
            extra_inputs=[build_artifact],
        )

        # ------------------------------------------------------------ pipeline
        codepipeline.Pipeline(
            self,
            f"{prefix}Pipeline",
            pipeline_name=f"{name_prefix}-pipeline",
            artifact_bucket=artifact_bucket,
            stages=[
                codepipeline.StageProps(
                    stage_name="Source",
                    actions=[source_action],
                ),
                codepipeline.StageProps(
                    stage_name="BuildAndTest",
                    actions=[build_action],
                ),
                codepipeline.StageProps(
                    stage_name="Deploy",
                    actions=[deploy_action],
                ),
            ],
        )


__all__ = ["PipelineStack"]
