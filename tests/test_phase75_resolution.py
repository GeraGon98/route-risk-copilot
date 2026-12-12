"""Phase 7.5 per-order resolution suggestions, decisions, review gate."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from app.api import router
from app.ingestion.usgs import normalize_feature
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import match_event
from app.resolution.prompt import build_model_input
from app.resolution.validate import ResolutionValidationError, validate_resolution_text
from app.storage.dynamodb import RouteRiskStore, decision_sk
from app.summarization.client import ConverseResult
from scripts.seed_shipments import seed

_ROOT = Path(__file__).resolve().parents[1]
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
EVENT_ID = "usgs#aka2026yltogv"

_SITUATION = (
    "La orden está a 12.3 km del epicentro según ROUTE_POINT_IN_RADIUS; el ETA cae dentro "
    "de la ventana de 48 h y el estado en tránsito expone la carga al riesgo sísmico sintético."
)
_RATIONALE = (
    "Retrasar el envío reduce exposición inmediata sin asumir daños en carretera no verificados; "
    "frente a monitoreo reforzado, un retraso corto es más prudente dado los 12.3 km citados."
)


def _suggestion(shipment_id: str) -> dict:
    return {
        "shipment_id": shipment_id,
        "recommended_action": "delay_shipment",
        "situation": _SITUATION,
        "rationale": _RATIONALE,
        "alternatives_brief": ["Monitoreo reforzado deja más incertidumbre operativa"],
        "confidence": "medium",
    }


def _valid_resolution_json(shipment_ids: list[str]) -> str:
    return json.dumps(
        {
            "suggestions": [_suggestion(sid) for sid in shipment_ids],
            "limitations": ["Datos sintéticos; sin verificación en campo ni daños reales"],
        }
    )


def _http_event(
    method: str,
    raw_path: str,
    *,
    path_id: str | None = None,
    body: str | None = None,
) -> dict:
    event: dict = {
        "requestContext": {"http": {"method": method}, "requestId": "req-p75"},
        "rawPath": raw_path,
    }
    if path_id is not None:
        event["pathParameters"] = {"id": path_id}
    if body is not None:
        event["body"] = body
    return event


def _ingest_minto(store: RouteRiskStore) -> list[str]:
    seed(_SHIPMENTS, table_name=store.table_name)
    payload = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    event = normalize_feature(payload)
    shipments = store.list_all_shipments_for_seed()
    links = match_event(event, shipments, DEFAULT_CONFIG, DEMO_CALCULATED_AT)
    store.save_event_with_links(event, links, datetime.now(UTC))
    return [link.shipment_id for link in links]


def test_prompt_allowlist_excludes_place_and_source() -> None:
    event = {
        "event_id": EVENT_ID,
        "event_type": "earthquake",
        "severity": "medium",
        "latitude": 65.0,
        "longitude": -149.0,
        "observed_at": "2026-12-11T00:00:00+00:00",
        "source_url": "https://evil.example/ignore-me",
        "place": "10 km NW of Evil",
    }
    links = [
        {
            "shipment_id": "SHP-1001",
            "distance_km": 12.3,
            "match_reason": "ROUTE_POINT_IN_RADIUS",
            "rule_version": "v1.0",
        }
    ]
    shipments = {
        "SHP-1001": {
            "shipment_id": "SHP-1001",
            "status": "in_transit",
            "eta": "2026-12-12T12:00:00+00:00",
            "customer_name": "Demo",
            "destination": {"city": "Fairbanks", "region": "AK"},
            "order": {"order_id": "ORD-1"},
            "delivery_address": {"label": "secret street 99"},
        }
    }
    user_msg = build_model_input(event, links, shipments, rule_version="v1.0", radius_km=75.0)
    assert "source_url" not in user_msg
    assert "secret street" not in user_msg
    assert "place" not in user_msg
    assert "SHP-1001" in user_msg


def test_validation_coverage_and_text_length() -> None:
    validate_resolution_text(
        _valid_resolution_json(["SHP-1"]),
        allowed_shipment_ids=frozenset({"SHP-1"}),
    )
    with pytest.raises(ResolutionValidationError):
        validate_resolution_text(
            _valid_resolution_json(["SHP-1", "SHP-2"]),
            allowed_shipment_ids=frozenset({"SHP-1"}),
        )
    short = json.dumps(
        {
            "suggestions": [
                {
                    **_suggestion("SHP-1"),
                    "situation": "corto",
                    "rationale": _RATIONALE,
                }
            ],
            "limitations": ["x"],
        }
    )
    with pytest.raises(ResolutionValidationError):
        validate_resolution_text(short, allowed_shipment_ids=frozenset({"SHP-1"}))


def test_validation_normalizes_loose_model_output() -> None:
    loose = {
        "suggestions": [
            {
                "shipment_id": "SHP-1",
                "recommended_action": "safe_stop",
                "situation": _SITUATION,
                "rationale": _RATIONALE,
                "comparison_with_alternatives": "Retrasar es peor por el ETA cercano.",
            }
        ]
    }
    out = validate_resolution_text(json.dumps(loose), allowed_shipment_ids=frozenset({"SHP-1"}))
    item = out.payload.suggestions[0]
    assert item.confidence == "medium"
    assert item.alternatives_brief == ["Retrasar es peor por el ETA cercano."]
    assert out.payload.limitations


def test_validation_rejects_removed_action() -> None:
    raw = json.dumps(
        {
            "suggestions": [{**_suggestion("SHP-1"), "recommended_action": "expedite_monitoring"}],
            "limitations": ["x"],
        }
    )
    with pytest.raises(ResolutionValidationError):
        validate_resolution_text(raw, allowed_shipment_ids=frozenset({"SHP-1"}))


def test_converse_returns_forced_tool_input(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.summarization import client as bedrock_client

    monkeypatch.setenv("BEDROCK_MODEL_ID", "us.amazon.nova-micro-v1:0")
    captured: dict = {}

    class _FakeRuntime:
        def converse(self, **kwargs):
            captured.update(kwargs)
            return {
                "output": {
                    "message": {
                        "content": [{"toolUse": {"name": "t", "input": {"suggestions": []}}}]
                    }
                },
                "usage": {"inputTokens": 5, "outputTokens": 6},
            }

    monkeypatch.setattr(bedrock_client, "_client", lambda: _FakeRuntime())
    result = bedrock_client.converse(
        "sys",
        "user",
        profile="resolution",
        tool={"name": "t", "description": "d", "schema": {"type": "object"}},
    )
    assert json.loads(result.text) == {"suggestions": []}
    assert captured["toolConfig"]["toolChoice"] == {"tool": {"name": "t"}}


def _mock_resolution(text: str):
    def _fake(meta, links, shipments_by_id, *, rule_version, radius_km):
        _ = (meta, links, shipments_by_id, rule_version, radius_km)
        return ConverseResult(text=text, latency_ms=12, input_tokens=3, output_tokens=4)

    return _fake


def test_resolution_cache_fingerprint(dynamodb_table: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BEDROCK_MODEL_ID", "us.amazon.nova-micro-v1:0")
    store = RouteRiskStore(table_name=dynamodb_table)
    link_ids = _ingest_minto(store)
    allowed = _valid_resolution_json(link_ids)

    with patch("app.resolution.service.invoke_resolution", _mock_resolution(allowed)):
        first = router.handler(
            _http_event(
                "POST",
                f"/events/{EVENT_ID}/resolutions/suggest",
                path_id=EVENT_ID,
            ),
            None,
        )
        second = router.handler(
            _http_event(
                "POST",
                f"/events/{EVENT_ID}/resolutions/suggest",
                path_id=EVENT_ID,
            ),
            None,
        )
    assert first["statusCode"] == 200
    assert second["statusCode"] == 200
    b1 = json.loads(first["body"])
    b2 = json.loads(second["body"])
    assert b1["cache_hit"] is False
    assert b2["cache_hit"] is True

    detail = store.get_event_detail(EVENT_ID)
    assert detail["resolutions"] is not None
    assert detail["resolutions"].get("stale") is False


def test_reset_event_resolution_state(dynamodb_table: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BEDROCK_MODEL_ID", "us.amazon.nova-micro-v1:0")
    store = RouteRiskStore(table_name=dynamodb_table)
    link_ids = _ingest_minto(store)
    with patch(
        "app.resolution.service.invoke_resolution",
        _mock_resolution(_valid_resolution_json(link_ids)),
    ):
        router.handler(
            _http_event(
                "POST",
                f"/events/{EVENT_ID}/resolutions/suggest",
                path_id=EVENT_ID,
            ),
            None,
        )
    store.save_decision(
        EVENT_ID,
        shipment_id=link_ids[0],
        chosen_action="delay_shipment",
        suggested_action="delay_shipment",
        operator_note="demo",
    )
    store.mark_reviewed(EVENT_ID)

    counts = store.reset_event_resolution_state(EVENT_ID)
    assert counts["decisions_deleted"] >= 1
    assert counts["resolution_rows_deleted"] >= 1
    detail = store.get_event_detail(EVENT_ID)
    assert detail["decisions"] == []
    assert detail["resolutions"] is None
    assert detail["event"]["review_status"] == "pending"


def test_decision_requires_link(dynamodb_table: str) -> None:
    store = RouteRiskStore(table_name=dynamodb_table)
    _ingest_minto(store)
    result = router.handler(
        _http_event(
            "POST",
            f"/events/{EVENT_ID}/decisions",
            path_id=EVENT_ID,
            body=json.dumps({"shipment_id": "SHP-9999", "chosen_action": "no_action"}),
        ),
        None,
    )
    assert result["statusCode"] == 400


def test_review_pending_then_ack(dynamodb_table: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BEDROCK_MODEL_ID", "us.amazon.nova-micro-v1:0")
    store = RouteRiskStore(table_name=dynamodb_table)
    link_ids = _ingest_minto(store)
    with patch(
        "app.resolution.service.invoke_resolution",
        _mock_resolution(_valid_resolution_json(link_ids)),
    ):
        router.handler(
            _http_event(
                "POST",
                f"/events/{EVENT_ID}/resolutions/suggest",
                path_id=EVENT_ID,
            ),
            None,
        )

    blocked = router.handler(
        _http_event("POST", f"/events/{EVENT_ID}/review", path_id=EVENT_ID, body="{}"),
        None,
    )
    assert blocked["statusCode"] == 409
    pending = json.loads(blocked["body"])["pending"]
    assert pending

    ok = router.handler(
        _http_event(
            "POST",
            f"/events/{EVENT_ID}/review",
            path_id=EVENT_ID,
            body=json.dumps({"acknowledge_pending_as_no_action": True}),
        ),
        None,
    )
    assert ok["statusCode"] == 200
    detail = store.get_event_detail(EVENT_ID)
    assert all(row.get("status") == "auto_no_action" for row in detail["decisions"])


def test_reconcile_deletes_orphan_decision(dynamodb_table: str) -> None:
    store = RouteRiskStore(table_name=dynamodb_table)
    link_ids = _ingest_minto(store)
    sid = link_ids[0]
    store.save_decision(
        EVENT_ID,
        shipment_id=sid,
        chosen_action="no_action",
        suggested_action=None,
        operator_note=None,
    )
    for ship in store.list_all_shipments_for_seed():
        ship["status"] = "delivered"
        store.put_shipment(ship)
    store.reconcile_event_links(EVENT_ID, calculated_at=DEMO_CALCULATED_AT)
    detail = store.get_event_detail(EVENT_ID)
    assert detail["links"] == []
    assert detail.get("decisions") == []
    gone = store._table.get_item(
        Key={"PK": f"EVENT#{EVENT_ID}", "SK": decision_sk(sid)},
    )
    assert "Item" not in gone