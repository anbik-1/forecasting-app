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

Registration steps:

1. Go to <https://data.gov.in/> and create an account.
2. From your profile, generate an API key (a long alphanumeric token).
3. Search the resource catalogue for **"Variety-wise Daily Market Prices Data
   of Commodity"** (the Agmarknet wholesale daily-price dataset — this is the
   feed we'll use to expand into ginger and cross-check cardamom).
4. Subscribe / whitelist the dataset for your key if the portal prompts.
5. Add to `.env`:

   ```env
   AGMARKNET_API_KEY=your-key-here
   ```

The ingestion code will remain a no-op for Agmarknet in MVP-Zero — this key
is only exercised once Unit 3 expansion lands.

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
