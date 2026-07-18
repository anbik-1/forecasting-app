# SETUP — external accounts & keys

This file is the single source of truth for what you (the operator) must
register externally, and **when in the project timeline** each becomes
required. Copy the shown env variable into your `.env` (see `.env.example`).

---

## Required now (MVP-Zero)

**None.** The MVP-Zero slice is fully self-contained:

- Data source is a public HTML page (Spices Board India daily prices).
- Storage is a local SQLite file under `./data/`.
- Forecast is deterministic / rules-based (no LLM).
- Dashboard is local Streamlit.

Just run `make bootstrap && make demo`.

---

## Required at Unit 3 (Agmarknet expansion, Sprint 2)

**Provider:** [data.gov.in](https://data.gov.in/)
**Env var:** `AGMARKNET_API_KEY`
**Cost:** free
**Ingestion module:** `ingestion/agmarknet.py`
**Resource:** [Variety-wise Daily Market Prices Data of Commodity](https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070)

The Agmarknet fetcher (`ingestion.agmarknet.fetch_agmarknet`) refuses to run
without this key. Instead of returning empty data silently, it raises
`IngestionError` with a pointer back to this section — the intent is that
the operator either registers the key or explicitly disables the source in
`sources_registry.enabled = false`.

### Registration steps

1. Go to <https://data.gov.in/> and click **Sign up** in the top-right.
   The portal accepts a plain email/password combo — no phone or KYC.

2. Verify your email (a confirmation link arrives within a minute or two).

3. Log in and open your profile menu → **My Account → API Key**.
   Click **Generate**.  You'll get a long alphanumeric token that looks like:

   ```
   579b464db66ec23bdd0000012ab1a3e7c1e4462a55f5b8bfa2a63xxx
   ```

   Copy it.

4. Search the resource catalogue for **"Variety-wise Daily Market Prices
   Data of Commodity"** — the Agmarknet wholesale daily-price dataset — and
   confirm the resource id matches the one baked into
   `Config.agmarknet_base_url`:

   ```
   9ef84268-d588-465a-a308-a864a43d0070
   ```

   Some datasets require you to click **Subscribe** on the resource page
   before your key is whitelisted; Agmarknet is currently open, but if you
   see 401/403 responses that's the first thing to check.

5. Add the key to your local `.env`:

   ```env
   AGMARKNET_API_KEY=579b464db66ec23bdd0000012ab1a3e7c1e4462a55f5b8bfa2a63xxx
   ```

   The key is loaded as a Pydantic `SecretStr` — it never appears in logs
   or config-dump output.

6. Verify locally with a dry-run (no DB writes):

   ```bash
   make ingest-dry SOURCE=agmarknet
   ```

   Expected output ends with `parsed_facts=N correlation_id=...`.  If you
   see `AGMARKNET_API_KEY not set` the `.env` isn't being picked up —
   confirm you're in the repo root and `pydantic-settings` can see it.

### Rate limits

data.gov.in publishes no hard rate limit, but the polite ceiling is
**~1000 requests/day**.  Our scheduler polls Agmarknet every 24h by default
(configured via the `sources_registry.poll_frequency_hours` seed), which is
well under any conceivable limit.

---

## Required at Unit 4 (LLM Extraction Agent, Sprint 3)

**Provider:** [Anthropic](https://console.anthropic.com/)
**Env var:** `ANTHROPIC_API_KEY`
**Cost:** pay-as-you-go (Claude tokens)

Registration steps:

1. Sign up at <https://console.anthropic.com/>.
2. Add a billing method (a small credit balance is enough to start).
3. Under **API keys**, create a key. It will look like `sk-ant-…`.
4. Add to `.env`:

   ```env
   ANTHROPIC_API_KEY=sk-ant-...
   ```

Until Unit 4 ships, the app does not import the Anthropic SDK — you can
happily leave this blank through MVP-Zero.

### Alternative: AWS Bedrock (non-Claude model, e.g. Mistral Large 3)

If you have **no Anthropic model access on Bedrock** but do have other Bedrock
models, run the LLM features against Bedrock's Converse API instead. No
`ANTHROPIC_API_KEY` is needed — you authenticate with your normal AWS
credentials (SSO or env vars).

1. In the Bedrock console, enable **model access** for your chosen model and
   create an **application inference profile** for it. Copy its ARN, e.g.
   `arn:aws:bedrock:us-east-1:<acct>:application-inference-profile/xxxx`.
2. Add to `.env`:

   ```env
   LLM_PROVIDER=bedrock
   BEDROCK_MODEL_ID=arn:aws:bedrock:us-east-1:<acct>:application-inference-profile/xxxx
   # REQUIRED when BEDROCK_MODEL_ID is an inference-profile ARN — the model
   # family cannot be inferred from an ARN (e.g. 'mistral', 'meta', 'amazon'):
   BEDROCK_PROVIDER=mistral
   # Optional overrides (defaults shown):
   # BEDROCK_MODEL_LABEL=mistral-large-3
   # BEDROCK_STRUCTURED_OUTPUT_METHOD=tool_calling   # or json_schema / json_mode
   ```

3. Ensure AWS credentials + region are active (`aws sts get-caller-identity`).
   The region is resolved dynamically per D-14 — no `AWS_REGION` hardcoding.

Routing is handled by `shared.llm_client.RealBedrockClient` (langchain-aws
`ChatBedrockConverse`); the extraction agent and Layer B are unchanged. For a
deployed stack, synth with `-c bedrock_enabled=true` so the Fargate task role
gets `bedrock:InvokeModel*` on the inference-profile + foundation-model ARNs.

---

## Required at Unit 1 (AWS Deploy, Sprint 6+)

**Provider:** Amazon Web Services
**Env vars:** *dynamically resolved — do NOT hardcode account id or region.*

Per decision **D-14** (see `../Journey/06-decision-log.md`), account id and
region are resolved at runtime by `shared.config.resolve_aws_region()` /
`shared.config.resolve_aws_account_id()`, in this order:

1. `AWS_REGION` / `AWS_DEFAULT_REGION` env vars.
2. `boto3.session.Session().region_name` — which honours the active AWS SSO
   profile.
3. `sts:GetCallerIdentity` for the account id.

Setup steps:

1. Have an AWS account you own or are authorised to deploy into.
2. Configure AWS SSO locally:

   ```bash
   aws configure sso
   aws sso login --profile <your-profile>
   ```

3. Export the profile in your shell:

   ```bash
   export AWS_PROFILE=<your-profile>
   ```

That's it — no `.env` entries, no repo edits. The code will refuse to run
against AWS if region is not resolvable (it will *never* silently default to
`us-east-1`).

---

## Optional (post-MVP)

| Service | Purpose | Env var |
|---|---|---|
| [Tavily](https://tavily.com/) | Web-search grounding for the extraction agent | `TAVILY_API_KEY` |
| [Langfuse](https://cloud.langfuse.com/) | LLM tracing / evaluation | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` |

Neither is used in MVP-Zero. They will get their own sections here when the
matching units ship.
