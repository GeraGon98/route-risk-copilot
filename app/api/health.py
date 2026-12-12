"""HTTP API Lambda handler — Phase 1: GET /health only."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

SERVICE_NAME = "route-risk-copilot"
# Set when matching v1 lands (Phase 2).
RULE_VERSION: str | None = None


def build_health_body() -> dict[str, Any]:
    return {
        "status": "ok",
        "rule_version": RULE_VERSION,
        "service": SERVICE_NAME,
        "time": datetime.now(UTC).isoformat(),
    }


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    _ = context
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "")
    path = event.get("rawPath") or event.get("path") or ""

    if method == "GET" and path == "/health":
        body = build_health_body()
        print(json.dumps({"event": "health", **body}))
        return {
            "statusCode": 200,
            "headers": {"content-type": "application/json"},
            "body": json.dumps(body),
        }

    return {
        "statusCode": 404,
        "headers": {"content-type": "application/json"},
        "body": json.dumps({"error": "not_found"}),
    }