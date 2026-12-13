# Phase 8 — Delivery checklist (2026-12-13)

Live demo (after 2026-12-13 zero-deploy): https://demo.d67iybag7b2kp.amplifyapp.com  
Repository: https://github.com/GeraGon98/route-risk-copilot  

## Measured metrics (PLAN §5)

| Metric | Value | Conditions |
|---|---|---|
| Ingest fixture / duplicate | 1 ingested / 1 duplicate | `POST /demo/ingest` mode `fixture`, 2026-12-11 |
| Live ingest sample | 5 events ingested | `mode live`, sample 2026-12-12 |
| Match links (Minto fixture) | 4 (after demo data refresh; was 9 on early seed) | `usgs#aka2026yltogv`, rule v1.0, 2026-12-12 |
| Labeled set P/R | 1.0 / 1.0 | 18 synthetic cases, `scripts.phase2 metrics`, 2026-12-11 |
| Bedrock event summary latency | ~0.9–1.7 s | Nova Micro `us-east-2`, Minto, 2026-12-12 |
| Summary tokens (in/out) | ~300–800 / ~150–560 | varies by link count; tool output v4 |
| Resolution batch tokens | 1407 / 488 | Reykjanes, 3 links, first suggest, 2026-12-12 |
| Resolution cache | 2nd `POST …/suggest` → `cache_hit=true` | same event, 2026-12-12 |
| DLQ poison test | 1 message | `phase6-invalid-payload`, purged after validation |
| Ingest/match p50 | CloudWatch dashboard `RouteRisk-Operations` | Saved query `RouteRiskIngestMetrics` |
| Hackathon AWS cost | FREE plan; Bedrock on-demand within daily cap | Confirm in Billing console before teardown |

Full table also mirrored in workspace `curso_aws/PLAN.md` §5.

## Data lineage (what is what)

| Layer | Source | Role |
|---|---|---|
| **Public** | USGS GeoJSON feed / FDSN query | Real earthquake events; coordinates, magnitude, time |
| **Synthetic** | `data/synthetic/shipments.json` (seed 42) | Fictional orders, customers, routes |
| **Rule** | `app/matching/rule.py` v1.0 | Creates `LINK#` rows: distance, `match_reason`, no LLM |
| **AI** | Amazon Bedrock Nova Micro | Event summary (`SUMMARY#`) and per-order suggestions (`RESOLUTION_SUGGEST#`); human `DECISION#` |

UI chips: “Datos sintéticos”, “Calculado por regla v1.0”, “Generado por IA”, “Sugerencia IA · no ejecuta cambios reales”.

## Proposal §12 — reviewer alignment

| Item | Status |
|---|---|
| Impact — real ops problem, no fake automation | Ready (README + video script) |
| Innovation — rule + bounded Bedrock | Implemented |
| AWS — named services in README/architecture | Documented |
| Functional — online demo | Live |
| Public GitHub + README | Public repo |
| Platform form (14 Dec+) | Pending user upload |
| Video ≤ 5 min | Pending recording |

## Proposal §12 — technical

| Item | Status |
|---|---|
| Public source adapter | USGS `app/ingestion/usgs` |
| Synthetic dataset | `data/synthetic/` |
| Idempotent ingest | DynamoDB conditional writes |
| Matching + tests | Phase 2 + pytest |
| API + UI | Phases 3–7.5 |
| AWS deploy documented | README + CDK |
| CloudWatch metrics | Dashboard + Insights |
| Cost budget | AWS Budget alerts (hackathon account) |
| P1 Bedrock summary | Phase 5 + tool output v4 |
| P2 queue/DLQ | Phase 6 evidence |
| Git secrets | CI `gitleaks`; no `.env` committed |

## Platform copy-paste (draft)

**Title:** RouteRisk Copilot  

**Brief description:** AWS hackathon MVP that ingests USGS earthquake alerts, links them to synthetic active shipments with a deterministic rule, and uses Amazon Bedrock to summarize risk and suggest per-order actions for human review.  

**Challenge solved:** Operations teams need to know which active shipments may be affected by a public disruption signal and what to review first—without a generic chatbot inventing matches.  

## Zero deploy from README only

Checklist: [`README.md`](../README.md) section **Deploy from zero (full stack + site)** — steps 1–5 (bundle → CDK → seed → ingest smoke → `publish_web.py`).

| Validation run | Result |
|---|---|
| 2026-12-13 | **OK:** `destroy` → bundle → `deploy` → seed 150 → fixture ingest (4 links) → `publish_web` job 1. Fix: orphan Scheduler group `route-risk-ingest` deleted manually when redeploy failed. New `WebUrl` / API endpoints (stack recreated). |

PLAN Fase 8 “Desplegar desde cero”: validated against README on this date.