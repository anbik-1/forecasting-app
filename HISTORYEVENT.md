# History / Event Log

A running log of notable changes made with Claude Code. Newest entries on top.

---

## 2026-07-18 — AWS deploy readiness: fix blockers so the stack is functional

**Why:** Preparing a real `cdk deploy`. A stack map found the deployed app would
come up **non-functional** (containers used ephemeral in-container SQLite + the
mock LLM) and the first deploy would deadlock on empty ECR. Fixed all of it.

**Changes:**
- `shared/config.py` — added `rds_cluster_endpoint/port/database/username/password`
  fields + a `model_validator` that assembles a `postgresql+psycopg://` URL from
  them when `DB_URL` is left at the SQLite default (an explicit `DB_URL` always
  wins). Fixes the app AND alembic (both read `Config.db_url`).
- `pyproject.toml` — added `psycopg[binary]>=3.2` (Postgres driver; libpq already
  in the images).
- `infra/stacks/himalayan_arb_stack.py` — inject `RDS_USERNAME`/`RDS_PASSWORD` as
  ECS secrets (from the Aurora secret); inject `LLM_PROVIDER`/`BEDROCK_*` env into
  all task defs (else containers fall back to the mock); ECR repos `IMMUTABLE` →
  `MUTABLE` (so `:latest` re-push works); new `service_desired_count` param (deploy
  at 0 first so services create without an image, then scale to 1).
- `infra/app.py` — read `llm_provider`/`bedrock_*`/`service_desired_count` context;
  auto-enable the Bedrock IAM grant when `llm_provider=bedrock`.
- `worker/main.py` — new `--task migrate` (runs `alembic upgrade head` + idempotent
  seed) for a one-off post-deploy ECS task.
- `infra/tests/test_stack.py` — fixed a pre-existing harness bug (`to_json()` now
  returns a dict, not a str — it had been erroring 12 tests); updated the ECR test
  to assert MUTABLE; applied universal tags in the fixture; excluded CDK-synth
  artifacts (asset bucket, awslogs-region, exec-ARN) from the no-hardcoded-literal
  scans. **33 infra tests green.**
- `tests/test_config_rds.py` — new: RDS→DB_URL assembly (encoding, explicit-wins,
  incomplete-parts error). **Main suite 309 green.**

Validated with `cdk synth` (dev, bedrock/mistral): template confirmed to carry the
LLM env (×3 task defs), RDS secrets (×3), MUTABLE ECR, and auto-granted Bedrock IAM.
Deploy (bootstrap → deploy@0 → build/push images → deploy@1 → migrate) is the next step.

---

## 2026-07-18 — Agmarknet: investigated no-key options, DEFERRED (no code change)

**Why:** No `AGMARKNET_API_KEY` (data.gov.in sign-up failing). Explored getting
Indian-mandi ginger data without the key.

**Findings:**
- The suggested tools do **not** bypass the key: `datagovindia` (PyPI) *requires*
  a data.gov.in key; `ChakshuGautam/agmarknet-scraper` is Node.js and *also* pulls
  pricing via the data.gov.in API (key required).
- Direct portal scrape is **not viable**: `agmarknet.gov.in` hard-403s all scripted
  requests (Google-Cloud WAF bot-block) — every endpoint, full browser headers,
  Kathmandu residential IP, no session cookie issued. A pure-`httpx` scraper would
  403 in dev *and* in Fargate; only a headless browser might pass (declined as too heavy).

**Decision:** defer Agmarknet. `ingestion/agmarknet.py` is unchanged — it stays behind
its `AGMARKNET_API_KEY` gate (raises `IngestionError` with a SETUP.md pointer when the
key is unset, which is the correct deferred state). Ginger continues to come from the
already-working **Kalimati official** source (no key). **No code written.** Revisit if
the free key is obtained or a maintained keyless mirror is found.

---

## 2026-07-18 — Add AWS Bedrock (Mistral Large 3) LLM backend

**Why:** No Anthropic model access on Bedrock, but other Bedrock models are
available. Chose **Mistral Large 3** (best structured-output reliability via
Bedrock Converse tool-use among the accessible models) and wired it as an
alternative LLM provider so the extraction agent (Unit 4) and Layer B reasoning
(Unit 6) can run without an Anthropic API key. Reached via an **application
inference profile**:
`arn:aws:bedrock:<region>:<acct>:application-inference-profile/<id>`
(the real ARN lives in `.env`, never hardcoded / never committed).

**Changes:**
- `pyproject.toml` — added `langchain-aws>=0.2` (base dep; `boto3` already present).
- `shared/config.py` — new fields: `llm_provider` (`anthropic`|`bedrock`, default
  `anthropic`), `bedrock_model_id` (id/inference-profile ARN), `bedrock_provider`
  (model family, e.g. `mistral` — REQUIRED with an ARN), `bedrock_model_label`
  (default `mistral-large-3`), `bedrock_structured_output_method`
  (`tool_calling`|`json_schema`|`json_mode`). Region still via `resolve_aws_region()`
  (D-14). Also **fixed the invalid `anthropic_model` default** `claude-sonnet-4-6-latest`
  → `claude-sonnet-4-6` (the `-latest` suffix is not a valid Anthropic-API slug).
- `shared/llm_client.py` — new `RealBedrockClient` (langchain-aws
  `ChatBedrockConverse` + `.with_structured_output(..., include_raw=True)`), added a
  `provider == "bedrock"` branch to `get_llm_client`, fixed the two hardcoded invalid
  slug fallbacks, exported `RealBedrockClient`. Unlike the Anthropic client, it
  **populates token usage + cost** from the Converse response.
- `shared/costs.py` — added `mistral-large-3` pricing row. Operator-confirmed
  2026-07-18: $0.50/1M input, $1.50/1M output → $0.0005/$0.0015 per 1k (audit-only).
- `infra/stacks/himalayan_arb_stack.py` — extended the `bedrock_enabled` IAM grant
  to also cover `application-inference-profile/*` + `inference-profile/*` (+ `*`-region
  `foundation-model/*`) and `bedrock:GetInferenceProfile`, since invoking through an
  application inference profile needs invoke on both the profile and the
  (cross-region) foundation models.
- `tests/test_llm_client.py` — new: factory dispatch (bedrock / missing-model-id /
  mock) + `RealBedrockClient.complete_structured` mapping and audit-row emission
  (langchain-aws handle stubbed; no network/boto3).
- `SETUP.md` — added a "Bedrock (non-Claude model)" activation subsection.
- `pyproject.toml` — relaxed `pydantic` / `pydantic-settings` / `boto3` from exact pins
  to `>=` (langchain-aws requires newer; suite is green against pydantic 2.13 / boto3 1.43).

**Not backtest-gated:** touches `shared/**`, `pyproject.toml`, `infra/**`, `tests/**`,
`SETUP.md` only — none of `forecast/**`, `extraction/prompts.py`, `backtest/scenarios.py`.
No `backtest_report.md` required.

**Verified 2026-07-18:**
- `pytest -q` → **305 passed** (300 baseline + 5 new); no new ruff violations on touched
  files (repo is pre-existingly lint-dirty at HEAD — 169 errors — unrelated to this change).
- **Live smoke test** against the Mistral Large 3 inference profile: structured output
  worked (`{'ok': True, 'color': 'green'}`); audit row captured real usage
  (`prompt_tokens=112, completion_tokens=24, cost_usd=0.000368`).
- Discovered during verification: `ChatBedrockConverse` needs an explicit `provider`
  when `model_id` is an ARN → added the `bedrock_provider` field + plumbing.

**Follow-ups for the user:**
- ~~Confirm Mistral Large 3 pricing~~ — done: $0.50/1M in, $1.50/1M out.
- The inference-profile ARN + `BEDROCK_PROVIDER=mistral` go in `.env` (already ignored by git).

---

## 2026-07-18 — Set up AWS Agent Toolkit

Installed the AWS Agent Toolkit (aws/agent-toolkit-for-aws): updated AWS CLI to
2.36.2, installed 15 AWS skills + the AWS MCP server (Claude Code / Kiro / OpenCode),
appended AWS agent rules to `CLAUDE.md`, committed as `e3d4d67` on `dev`. Auth via
temporary SSO STS creds (AdministratorAccess). MCP server
requires a new Claude Code session to activate.
