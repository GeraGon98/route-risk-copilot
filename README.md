# RouteRisk Copilot

Hackathon prototype on AWS: ingest public disruption signals (USGS earthquakes), deterministically link them to **synthetic** shipments, and optionally explain precomputed evidence with Amazon Bedrock.

## Problem

Operations teams often learn about external disruptions after routes or orders are affected. A public feed does not say which active shipments matter; this MVP shows a traceable rule-based link plus human review.

## Scope (current)

- **Phase 3 (AWS):** DynamoDB single-table, `POST /demo/ingest` (`fixture`|`live`), shipments/events APIs, structured logs + saved Insights query (`us-east-2`).
- **Phase 2 (local):** USGS adapter, matching rule v1, synthetic data, labeled metrics.
- **Next:** UI (Amplify), Bedrock summary (see project plan).

## Exclusions

- Real logistics data, carrier integrations, or automated shipment actions.
- RAG, multi-agent flows, fine-tuning, Kubernetes.
- Production-grade auth (optional later).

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
web/               Static UI (later)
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

Teardown:

```powershell
npm run destroy
```

## License

MIT unless your team rules require otherwise.