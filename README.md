# RouteRisk Copilot

Hackathon prototype on AWS: ingest public disruption signals (USGS earthquakes), deterministically link them to **synthetic** shipments, and optionally explain precomputed evidence with Amazon Bedrock.

## Problem

Operations teams often learn about external disruptions after routes or orders are affected. A public feed does not say which active shipments matter; this MVP shows a traceable rule-based link plus human review.

## Scope (current)

- **Phase 1 (implemented):** `GET /health` on API Gateway HTTP API → Lambda (Python) in `us-east-2`.
- **Next:** matching, DynamoDB, UI, Bedrock (see project plan).

## Exclusions

- Real logistics data, carrier integrations, or automated shipment actions.
- RAG, multi-agent flows, fine-tuning, Kubernetes.
- Production-grade auth (optional later).

## Repository layout

```text
app/api/           Lambda handlers (Python)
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

Copy `.env.example` to `.env` and set your AWS profile and region (never commit `.env`).

## Deploy / destroy (Phase 1)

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

After deploy, open the `HealthUrl` output:

```powershell
curl.exe (aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='HealthUrl'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
```

Teardown:

```powershell
npm run destroy
```

## License

MIT unless your team rules require otherwise.