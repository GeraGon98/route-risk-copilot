# Phase 3 evidence (AWS, 2026-12-11)

## Deploy outputs

| Output | Value |
| --- | --- |
| ApiEndpoint | `https://3anz6qm6x9.execute-api.us-east-2.amazonaws.com` |
| TableName | `RouteRiskCopilot-RouteRiskTable3181DE65-7BR750HEULI6` |
| Logs query | `RouteRiskIngestMetrics` (CloudWatch Logs Insights) |

## CI / local

- `uv run ruff check .` — pass
- `uv run pytest` — 28 passed
- `uv run python scripts/verify_lambda_bundle.py` — pass
- `npx cdk diff RouteRiskCopilot` — updates Lambda code/routes, adds table (HTTP API retained)

## L3 curl (fixture)

```text
POST /demo/ingest {"mode":"fixture"} → events_ingested=1 links_created=9
POST /demo/ingest {"mode":"fixture"} → events_duplicate=1 links_created=0
GET /events/usgs%23aka2026yltogv → 9 links, rule_version v1.0
GET /shipments → count=22 active
GET /health → rule_version v1.0
```

DynamoDB `Query` on `PK=EVENT#usgs#aka2026yltogv` → **10** items (1 `META` + 9 `LINK#*`).

## Live ingest

`POST /demo/ingest {"mode":"live"}` → `events_ingested=5`, `links_created=4` (sample run 2026-12-12 UTC).

## Seed

```powershell
$env:AWS_PROFILE="hackathon-cf"
$env:AWS_DEFAULT_REGION="us-east-2"
$env:TABLE_NAME=(aws cloudformation describe-stacks --stack-name RouteRiskCopilot --query "Stacks[0].Outputs[?OutputKey=='TableName'].OutputValue" --output text --profile hackathon-cf --region us-east-2)
uv run python scripts/seed_shipments.py
```

First run: `inserted=25`. Re-run: `skipped=25`.

## L3 check

Ingest the fixture twice and compare counts; open event detail and confirm `match_reason` / `distance_km` match Phase 2 demo (e.g. `SHP-1002` distance `0`, `ROUTE_POINT_IN_RADIUS`).