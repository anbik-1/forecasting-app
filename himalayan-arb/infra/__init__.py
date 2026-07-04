"""AWS CDK v2 infrastructure package for himalayan-arb (Unit 1).

Every construct in this package follows two invariants (D-14):

1. **NO hardcoded AWS account IDs, regions, or ARNs.**  All AWS-scoped values
   are resolved at synth time from context (``cdk --context ...``), environment
   variables (``CDK_DEFAULT_ACCOUNT`` / ``CDK_DEFAULT_REGION`` /
   ``CDK_DEPLOY_*``), or ``shared.config.resolve_aws_*`` helpers.

2. **Every logical ID and resource name is stage-prefixed.**  A single stack
   class can be instantiated per stage (dev/staging/prod) side-by-side in one
   account.  See :mod:`infra.stacks.himalayan_arb_stack`.

Entry points
------------
* :mod:`infra.app` — CDK app; ``python -m infra.app`` (also ``cdk`` reads
  this via ``cdk.json``).
* :mod:`infra.stacks.himalayan_arb_stack` — the main workload stack.
* :mod:`infra.stacks.pipeline_stack` — optional CI/CD pipeline, gated by the
  ``include_pipeline`` context flag.
"""

from __future__ import annotations

__all__: list[str] = []
