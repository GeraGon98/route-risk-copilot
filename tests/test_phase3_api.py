"""HTTP router validation and error paths."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from app.api import router
from app.ingestion.usgs_fetch import UsgsFetchError
from scripts.seed_shipments import seed
from tests.demo_data import active_shipment_count, minto_fixture_link_count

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
    assert body["links_created"] == minto_fixture_link_count()

    detail = router.handler(
        _http_event("GET", f"/events/{EVENT_ID}", path_id=EVENT_ID),
        None,
    )
    payload = json.loads(detail["body"])
    assert payload["event"]["event_id"] == EVENT_ID
    assert len(payload["links"]) == minto_fixture_link_count()
    first = payload["links"][0]
    assert "match_reason" in first
    assert "distance_km" in first


def test_list_shipments_active_count(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    result = router.handler(_http_event("GET", "/shipments"), None)
    body = json.loads(result["body"])
    assert result["statusCode"] == 200
    assert body["count"] == active_shipment_count()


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
        _http_event(
            "POST",
            f"/events/{EVENT_ID}/review",
            path_id=EVENT_ID,
            body={"acknowledge_pending_as_no_action": True},
        ),
        None,
    )
    assert reviewed["statusCode"] == 200
    assert json.loads(reviewed["body"])["event"]["review_status"] == "reviewed"


def test_list_events_after_minto_ingest(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    router.handler(_http_event("POST", "/demo/ingest", body={"mode": "fixture"}), None)
    result = router.handler(_http_event("GET", "/events"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["count"] == 1
    row = body["events"][0]
    assert row["event_id"] == EVENT_ID
    assert row["link_count"] == minto_fixture_link_count()
    assert row["review_status"] == "pending"
    assert "source_url" in row

    detail = router.handler(
        _http_event("GET", f"/events/{EVENT_ID}", path_id=EVENT_ID),
        None,
    )
    links = json.loads(detail["body"])["links"]
    assert len(links) == minto_fixture_link_count()


def test_duplicate_fixture_ingest_no_extra_links(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    first = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "fixture"}),
        None,
    )
    assert json.loads(first["body"])["links_created"] == minto_fixture_link_count()
    second = router.handler(
        _http_event("POST", "/demo/ingest", body={"mode": "fixture"}),
        None,
    )
    dup = json.loads(second["body"])
    assert dup["events_duplicate"] == 1
    assert dup["links_created"] == 0
    assert dup["events_ingested"] == 0

    listed = json.loads(router.handler(_http_event("GET", "/events"), None)["body"])
    assert listed["count"] == 1
    assert listed["events"][0]["link_count"] == minto_fixture_link_count()


def test_review_persisted_on_get(dynamodb_table: str) -> None:
    _seed(dynamodb_table)
    router.handler(_http_event("POST", "/demo/ingest", body={"mode": "fixture"}), None)
    router.handler(
        _http_event(
            "POST",
            f"/events/{EVENT_ID}/review",
            path_id=EVENT_ID,
            body={"acknowledge_pending_as_no_action": True},
        ),
        None,
    )
    detail = json.loads(
        router.handler(
            _http_event("GET", f"/events/{EVENT_ID}", path_id=EVENT_ID),
            None,
        )["body"]
    )
    assert detail["event"]["review_status"] == "reviewed"
    listed = json.loads(router.handler(_http_event("GET", "/events"), None)["body"])
    assert listed["events"][0]["review_status"] == "reviewed"