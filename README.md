# RouteRisk Copilot

**Demo (Amplify):** https://demo.d1imdkeaxdmk0q.amplifyapp.com

Hackathon prototype on AWS: ingest public disruption signals (USGS earthquakes), deterministically link them to **synthetic** shipments, and optionally explain precomputed evidence with Amazon Bedrock.

## Problem

Operations teams often learn about external disruptions after routes or orders are affected. A public feed does not say which active shipments matter; this MVP shows a traceable rule-based link plus human review.

## Scope (shipped)

| Phase | Capability |
|---|---|
| P0 | USGS ingest, rule v1 matching, DynamoDB, HTTP API, Amplify UI |
| P1 | Bedrock event summaries (cached, daily quota) |
| P2 | EventBridge Scheduler → SQS → async match worker + DLQ |
| P3 | CloudWatch dashboard `RouteRisk-Operations`, CI (ruff, pytest, CDK synth, gitleaks) |
| UX | Orders/events tabs, map modal, resolution copilot per affected order (7.5) |

Console copy is Spanish; this README is English for judges and GitHub.

## Architecture

See [`docs/architecture.md`](docs/architecture.md) and the mermaid diagram in the workspace execution plan.

**AWS (region `us-east-2`):** Amplify Hosting · API Gateway HTTP API · Lambda (API, ingest producer, match consumer) · DynamoDB (single table, TTL) · EventBridge Scheduler · SQS + DLQ · Amazon Bedrock (Nova Micro) · CloudWatch Logs + dashboard.

## What is synthetic, public, rule-based, and AI-generated

| Kind | Source | In the demo |
|---|---|---|
| **Public** | [USGS](https://earthquake.usgs.gov/) GeoJSON | Real earthquake events (time, magnitude, coordinates) |
| **Synthetic** | `data/synthetic/shipments.json` (seed 42) | Fictional orders, customers, ETAs, route points |
| **Rule** | `app/matching/rule.py` v1.0 | `LINK#` rows: `distance_km`, `match_reason`; no LLM |
| **AI** | Amazon Bedrock | Event summary and per-order **suggestions** only; operators save **decisions** |

The UI labels these layers explicitly. Bedrock output is schema-validated; suggestions do not execute carrier actions.

## Results (measured)

Hackathon metrics with dates and conditions: [`docs/phase8-delivery.md`](docs/phase8-delivery.md). Labeled matching on synthetic data: precision/recall **1.0 / 1.0** (18 cases, not real-world performance).

## Estimated cost (hackathon account)

- **FREE plan** project: DynamoDB on-demand at demo scale, Lambda/SQS/Scheduler within free-tier bands, Amplify hosting for static files.
- **Bedrock:** pay-per-use per summary/suggest call; capped at **40 invocations/day** in app config (shared summary + resolution).
- **After demo window:** run `npm run destroy` in `infrastructure/` and confirm empty stacks (see PLAN D6).

## Limitations

- Synthetic shipments only; no TMS, GPS, or road-closure data.
- Matching is geodesic radius + ETA window, not real routing or damage models.
- USGS place names are shown in the UI but are not fed verbatim into Bedrock prompts (allow-listed fields only).
- Resolution suggestions may truncate when more than 10 links match (UI warning).
- English README; Spanish operator UI.

## Exclusions

- Real logistics data, carrier integrations, or automated shipment actions.
- RAG, multi-agent flows, fine-tuning, Kubernetes.
- Production-grade auth (Cognito deferred).

## Repository layout

```text
app/api/           Lambda handlers (Python)
app/ingestion/     Source adapters (pure)
app/matching/      Rule v1 (pure)
app/synthetic/     Seeded demo data generator
data/fixtures/     Recorded USGS GeoJSON (attributed)
data/synthetic/    Versioned fictional shipments + labeled cases
scripts/           Phase 2 CLI, seed_shipments, verify_lambda_bundle
app/storage/       DynamoDB access layer
infrastructure/    AWS CDK (TypeScript)
web/               Static UI (Amplify)
tests/             pytest
docs/              architecture notes
```

## Local development (Windows)

```powershell
cd route-risk-copilot
uv sync
uv run ruff check .
uv run pytest
```

### Phase 2 matching (local, reproducible)

```powershell
uv run --locked python -m scripts.phase2 generate --seed 42
uv run --locked python -m scripts.phase2 demo
uv run --locked python -m scripts.phase2 metrics
```

`demo` prints match links for the recorded Minto USGS fixture against `data/synthetic/shipments.json` and shows fictional order context separately. `metrics` reports precision/recall on the hand-labeled synthetic set only.

Copy `.env.example` to `.env` and set your AWS profile and region (never commit `.env`).

## Deploy / destroy (Phase 3)

Prerequisites: Node.js 22+, AWS CLI logged in (`aws login`), CDK CLI via `npx` in `infrastructure/`.

```powershell
cd infrastructure
npm ci
$env:AWS_PROFILE = "hackathon-cf"
$env:CDK_DEFAULT_ACCOUNT = (aws sts get-caller-identity --query Account --output text)
$env:CDK_DEFAULT_REGION = "us-east-2"

npx cdk bootstrap   # once per account/region
npx cdk diff RouteRiskCopilot
npm run deploy
```

Seed synthetic shipments (once per table; idempotent):

```powershell
$env:TABLE_NAME = (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='TableName'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
uv run python scripts/seed_shipments.py
```

Smoke test (use a JSON file for the body on Windows):

```powershell
$base = (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='ApiEndpoint'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
'{"mode":"fixture"}' | Out-File -Encoding ascii ingest.json
curl.exe -s "$base/health"
curl.exe -s -X POST "$base/demo/ingest" -H "content-type: application/json" --data-binary "@ingest.json"
curl.exe -s "$base/events/usgs%23aka2026yltogv"
```

Event ids in paths must encode `#` as `%23`. Evidencia: `docs/phase3-evidence.md`.

## Phase 4 — UI y publicación

Tras desplegar el stack (incluye app Amplify vacía y CORS hacia `WebUrl`):

```powershell
cd infrastructure
$env:AWS_PROFILE = "hackathon-cf"
$env:CDK_DEFAULT_REGION = "us-east-2"
npm run deploy

cd ..
uv run python scripts/publish_web.py --profile hackathon-cf --region us-east-2
```

Open `WebUrl`. Demo path: **Events** → Minto earthquake → **Resumen IA** → **Ver mapa** → **Resolver** on orders → **Marcar revisada**. Optional: `POST /demo/ingest` with `fixture` or live USGS feed. Video script (Spanish, ≤5 min): platform copy in `docs/phase8-delivery.md`; full timing script in team workspace `curso_aws/Guion-video-route-risk.md`.

Reset Minto suggestions/decisions before recording: `uv run python scripts/reset_event_resolutions.py` (see script `--help`).

Republicar solo la UI: repetir `publish_web.py` (no hace falta redesplegar la API).

Desarrollo local del frontend: copia `web/config.example.js` → `web/config.js` con tu `ApiEndpoint`; sirve `web/` con cualquier servidor estático. Para CORS desde localhost, redeploy con `$env:CORS_ALLOW_ORIGIN="http://127.0.0.1:8080"`.

Evidencia y costos P0: `docs/phase4-evidence.md`, diagrama en `docs/architecture.md`.

Teardown:

```powershell
npm run destroy
```

## License

MIT unless your team rules require otherwise.