# RouteRisk Copilot

**Demo (Amplify):** use stack output `WebUrl` after deploy (example from last zero-deploy: `https://demo.d67iybag7b2kp.amplifyapp.com`)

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
- **After demo window:** run teardown in [Deploy from zero](#deploy-from-zero-full-stack--site) and confirm no `RouteRiskCopilot` stack in CloudFormation.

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
scripts/           seed_shipments, publish_web, build_lambda_bundle, …
app/storage/       DynamoDB access layer
infrastructure/    AWS CDK (TypeScript)
web/               Static UI (Amplify)
tests/             pytest
docs/              architecture notes
```

## Local development (Windows)

From the **repository root** (folder that contains `app/`, `web/`, `infrastructure/`):

```powershell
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

`demo` prints match links for the recorded Minto USGS fixture against `data/synthetic/shipments.json`. `metrics` reports precision/recall on the hand-labeled synthetic set only.

Optional: copy `.env.example` → `.env` for local defaults (never commit `.env`).

---

## Deploy from zero (full stack + site)

Use a single AWS profile and **`us-east-2`** for this project. Replace `hackathon-cf` with your profile name.

### Prerequisites

- [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) **2.32+** with `aws login` completed: `aws sts get-caller-identity --profile hackathon-cf`
- **Node.js 22+** and **uv** (Python 3.12)
- Git clone of this repo; all commands below assume the **repository root** unless noted

### 1. Python deps and Lambda bundle

CDK packages `dist/lambda_bundle` for Lambda (ARM64). Build it before the first deploy (required on Windows / OneDrive; CI does the same):

```powershell
uv sync
uv run python scripts/build_lambda_bundle.py
uv run python scripts/verify_lambda_bundle.py
```

### 2. Deploy AWS (CDK)

```powershell
cd infrastructure
npm ci
$env:AWS_PROFILE = "hackathon-cf"
$env:CDK_DEFAULT_REGION = "us-east-2"
$env:CDK_DEFAULT_ACCOUNT = (aws sts get-caller-identity --profile hackathon-cf --query Account --output text)
npx cdk bootstrap aws://$env:CDK_DEFAULT_ACCOUNT/us-east-2   # once per account/region
npm run deploy
cd ..
```

Stack name: **`RouteRiskCopilot`**. Note outputs `ApiEndpoint`, `WebUrl`, `AmplifyAppId`, `TableName`.

### 3. Seed synthetic shipments

From **repository root**:

```powershell
$env:AWS_PROFILE = "hackathon-cf"
$env:AWS_REGION = "us-east-2"
$env:TABLE_NAME = (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='TableName'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
uv run python scripts/seed_shipments.py
```

Idempotent: safe to re-run. Does not load USGS events (step 4).

### 4. API smoke test

```powershell
$base = (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='ApiEndpoint'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
curl.exe -s "$base/health"
'{"mode":"fixture"}' | Out-File -Encoding ascii ingest.json
curl.exe -s -X POST "$base/demo/ingest" -H "content-type: application/json" --data-binary "@ingest.json"
curl.exe -s "$base/events/usgs%23aka2026yltogv"
```

Event ids in URLs must encode `#` as `%23`. Expect `health` OK, ingest JSON with links, event detail with `links`.

### 5. Publish static UI to Amplify

`publish_web.py` zips `web/`, injects `config.js` with `ApiEndpoint`, and deploys to the Amplify **demo** branch created by CDK:

```powershell
uv run python scripts/publish_web.py --profile hackathon-cf --region us-east-2
```

Open **`WebUrl`** from stack outputs (or README demo link after first deploy). The site will not work until this step runs.

Republish UI only (no API redeploy): repeat step 5.

**Local UI dev:** copy `web/config.example.js` → `web/config.js` with your API base; serve `web/` statically. For browser CORS from localhost, redeploy CDK once with `$env:CORS_ALLOW_ORIGIN="http://127.0.0.1:8080"` in step 2.

### 6. Browser check (manual)

**Events** → Minto earthquake → **Resumen IA** → **Ver mapa** → **Resolver** → **Marcar revisada**. Chips: “Datos sintéticos”, “Calculado por regla v1.0”.

Video script: `docs/phase8-delivery.md` (platform copy); timing script in team workspace `curso_aws/Guion-video-route-risk.md`.

Reset Minto IA suggestions before a demo recording:

```powershell
uv run python scripts/reset_event_resolutions.py
```

(requires `TABLE_NAME` as in step 3)

**Video demo — spread orders across events (e.g. Mexico Suchiate):** after live ingest (`{"mode":"live"}`), reposition 10 shipments and rematch:

```powershell
uv run python scripts/apply_presentation_shipments.py
uv run python scripts/rematch_events.py
```

Edit `data/synthetic/presentation_assignments.json` to change which `event_id` gets 1–3 `shipment_ids`.

### Teardown (destroy all AWS resources)

From **repository root**:

```powershell
cd infrastructure
$env:AWS_PROFILE = "hackathon-cf"
$env:CDK_DEFAULT_REGION = "us-east-2"
$env:CDK_DEFAULT_ACCOUNT = (aws sts get-caller-identity --profile hackathon-cf --query Account --output text)
npm run destroy
cd ..
```

Confirm in CloudFormation that stack `RouteRiskCopilot` is gone. Amplify app and DynamoDB table are removed with the stack.

**If a later `npm run deploy` fails** with `ScheduleGroup` `route-risk-ingest` already exists: the group can outlive a failed or partial destroy. Wait until it finishes deleting, or run:

```powershell
aws scheduler delete-schedule-group --name route-risk-ingest --profile hackathon-cf --region us-east-2
```

Then deploy again. After a full successful destroy+deploy, `WebUrl` and `ApiEndpoint` **change** — always republish the UI (step 5) and update bookmarks.

### Re-deploy after teardown

Repeat steps **1 → 5**. Re-seed and re-ingest (steps 3–4); previous table data is lost on destroy.

Further evidence: `docs/phase3-evidence.md`, `docs/phase4-evidence.md`, `docs/architecture.md`.

---

## License

MIT unless your team rules require otherwise.