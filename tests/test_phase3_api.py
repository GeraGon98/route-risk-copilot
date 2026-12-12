"""HTTP router validation and error paths."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from app.api import router
from app.ingestion.usgs_fetch import UsgsFetchError
from scripts.seed_shipments import seed

_ROOT = Path(__file__).resolve().parents[1]
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
EVENT_ID = "usgs#aka2026yltogv"


def _http_event(
    method: str,
    raw_path: str,
    *,
    body: dict | None = None,
    path_id: str | None = None,
) -> dict:
    event: dict = {
        "requestContext": {"http": {"method": method}, "requestId": "req-test"},
        "rawPath": raw_path,
    }
    if path_id is not None:
        event["pathParameters"] = {"id": path_id}
    if body is not None:
        event["body"] = json.dumps(body)
    return event


def _seed(dynamodb_table: str) -> None:
    seed(_SHIPMENTS, table_name=dynamodb_table)


def test_health_rule_version(dynamodb_table: str) -> None:
    _ = dynamodb_table
    result = router.handler(_http_event("GET", "/health"), None)
    body = json.loads(result["body"])
    assert result["statusCode"] == 200
    assert body["rule_version"] == "v1.0"


def test_invalid_ingest_mode(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    result = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "bogus"}),
        None,
    )
    assert result["statusCode"] == 400


def test_invalid_event_id_returns_400(dynamodb_table: str) -> None:
    _ = dynamodb_table
    result = router.handler(
        _http_event("GET", "/events/bad-id", path_id="bad-id"),
        None,
    )
    assert result["statusCode"] == 400


def test_get_event_not_found(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    result = router.handler(
        _http_event("GET", f"/events/{EVENT_ID}", path_id=EVENT_ID),
        None,
    )
    assert result["statusCode"] == 404


def test_fixture_ingest_via_http(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    result = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "fixture"}),
        None,
    )
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["links_created"] == 9

    detail = router.handler(
        _http_event("GET", f"/events/{EVENT_ID}", path_id=EVENT_ID),
        None,
    )
    payload = json.loads(detail["body"])
    assert payload["event"]["event_id"] == EVENT_ID
    assert len(payload["links"]) == 9
    first = payload["links"][0]
    assert "match_reason" in first
    assert "distance_km" in first


def test_list_shipments_active_count(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    result = router.handler(_http_event("GET", "/shipments"), None)
    body = json.loads(result["body"])
    assert result["statusCode"] == 200
    assert body["count"] == 22


def test_live_source_failure_no_partial_writes(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    with patch("app.api.ingest.fetch_normalized_live", side_effect=UsgsFetchError("down")):
        result = router.handler(
            _http_event("POST", "/demo/ingest", body={"mode": "live"}),
            None,
        )
    assert result["statusCode"] == 502
    events = router.handler(_http_event("GET", "/events"), None)
    assert json.loads(events["body"])["count"] == 0


def test_review_flow(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    router.handler(_http_event("POST", "/demo/ingest", body={"mode": "fixture"}), None)
    reviewed = router.handler(
        _http_event("POST", f"/events/{EVENT_ID}/review", path_id=EVENT_ID),
        None,
    )
    assert reviewed["statusCode"] == 200
    assert json.loads(reviewed["body"])["event"]["review_status"] == "reviewed"