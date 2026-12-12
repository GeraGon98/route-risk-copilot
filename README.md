# RouteRisk Copilot

Hackathon prototype (AWS): ingest public disruption signals (e.g. USGS earthquakes), deterministically link them to **synthetic** shipments, and optionally explain precomputed evidence with Amazon Bedrock.

**Status:** repository initialized — implementation in progress during the Código Facilito AWS hackathon (Dec 2026).

## Problem

Operations teams often learn about external disruptions after routes or orders are already affected. A public feed alone does not say which active shipments matter; this MVP shows a traceable rule-based link plus human review.

## Planned stack

- **P0:** Lambda, API Gateway, DynamoDB, Amplify Hosting, CloudWatch Logs  
- **P1:** Amazon Bedrock (on-demand summaries, validated JSON)  
- **P2:** EventBridge Scheduler, SQS + DLQ  

## Repository layout

See `docs/architecture.md` (to be filled as components land).

## Local setup

```bash
# Python 3.12+ recommended
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -e ".[dev]"
pytest
```

## Deploy

Infrastructure (AWS CDK) under `infrastructure/` — deploy steps will be documented in Phase 1 of the hackathon plan.

## License

MIT (or adjust before public release if required by team rules.)