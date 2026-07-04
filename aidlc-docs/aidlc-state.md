# AI-DLC State Tracking

## Project Information
- **Project Name**: Nepal Cash-Crop Price Forecasting Agent System
- **Codename**: `himalayan-arb` (working title)
- **Project Type**: Greenfield
- **Start Date**: 2026-07-03T21:02:30Z
- **Current Stage**: INCEPTION - Requirements Analysis (with parallel research in-flight)

## Workspace State
- **Existing Code**: No
- **Reverse Engineering Needed**: No
- **Workspace Root**: /home/ec2-user/environment

## Code Location Rules
- **Application Code**: Workspace root (planned: `himalayan-arb/` with backend/, worker/, frontend/, infra/)
- **Documentation**: `aidlc-docs/` only

## Commodities In Scope
1. Large Cardamom (Alaichi) — *Amomum subulatum* (large/black, NOT green *Elettaria*)
2. Ginger (Aduwa)
3. Broom Grass (Amriso / Kucho / Amliso)

## Realistic Success Targets (revised from user's 95% claim)
- **Directional accuracy**: 60–70% on 1–4 week horizon, per commodity per grade
- **Coverage**: All 3 crops, at least 2 grade tiers for cardamom, fresh/dried split for ginger
- **Latency**: Signal generated within 24–72h of underlying event
- **Traceability**: Every forecast backed by ≥3 dated/sourced facts with tier + confidence
- **Backtest**: Validated against known historical shocks before capital deployment

## Stage Progress
- [x] Workspace Detection (2026-07-03T21:02:30Z)
- [x] Requirements Analysis (2026-07-03T21:43:00Z)
- [x] User Stories (2026-07-04T05:43:00Z)
- [x] Workflow Planning (2026-07-04T05:43:00Z)
- [x] Application Design (2026-07-04T05:43:00Z)
- [x] Units Generation (2026-07-04T05:43:00Z)
- [x] MVP-Zero Construction (2026-07-04T07:10:34Z) — vertical slice: U1 bootstrap + U2 schema + U3 (Spices Board only) + U6 Layer A/C rules-based forecast + U8 Streamlit dashboard, cardamom-only, SQLite-local, 98 tests passing
- [ ] Per-unit expansion: U3 (Agmarknet, Kathmandu Post RSS), U4 (LLM Extraction), U5 (Reconciliation), U6 Layer B (LLM Reasoning), U7 (Backtest Harness), U9 (Alerting)
- [ ] Cloud migration: U1 CDK/AWS deploy
- [ ] Build & Test (full integration + backtest suite)
