"""Phase 6.5: display fields, message serde, list_events pagination."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.ingestion.usgs import normalize_feature
from app.storage.dynamodb import RouteRiskStore
from app.summarization.prompt import build_model_input
from app.workers.messages import event_to_message, parse_match_message
from scripts.seed_shipments import seed

_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"


def test_normalize_preserves_mag_and_place() -> None:
    raw = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    event = normalize_feature(raw)
    assert event.magnitude == pytest.approx(5.2)
    assert event.place == "8 km NNW of Minto, Alaska"


def test_normalize_without_place() -> None:
    raw = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    del raw["properties"]["place"]
    event = normalize_feature(raw)
    assert event.magnitude == pytest.approx(5.2)
    assert event.place is None


def test_message_roundtrip_with_labels() -> None:
    raw = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    event = normalize_feature(raw)
    body = json.dumps(event_to_message(event))
    restored = parse_match_message(body)
    assert restored.magnitude == event.magnitude
    assert restored.place == event.place


def test_message_roundtrip_legacy_without_labels() -> None:
    payload = {
        "schema_version": 1,
        "event_id": "usgs#legacy1",
        "source": "usgs",
        "source_url": "https://earthquake.usgs.gov/earthquakes/eventpage/legacy1",
        "event_type": "earthquake",
        "latitude": 65.0,
        "longitude": -149.0,
        "observed_at": "2026-12-11T00:00:00+00:00",
        "severity": "medium",
    }
    restored = parse_match_message(json.dumps(payload))
    assert restored.magnitude is None
    assert restored.place is None


def test_list_events_pagination_over_fifty(dynamodb_table: str) -> None:
    store = RouteRiskStore()
    base = datetime(2026, 1, 1, tzinfo=UTC)
    from app.ingestion.usgs import NormalizedEvent

    for idx in range(55):
        event = NormalizedEvent(
            event_id=f"usgs#pagetest{idx:02d}",
            source="usgs",
            source_url=f"https://earthquake.usgs.gov/earthquakes/eventpage/pagetest{idx:02d}",
            event_type="earthquake",
            latitude=65.0,
            longitude=-149.0,
            observed_at=base.replace(day=1 + (idx % 28)),
            severity="low",
            magnitude=4.5,
            place=f"Test place {idx}",
        )
        store.save_event_with_links(event, [], datetime.now(UTC))

    listed = store.list_events(limit=200)
    assert len(listed) >= 55


def test_shipments_include_order_and_delivery(dynamodb_table: str) -> None:
    seed(_SHIPMENTS, table_name=dynamodb_table)
    store = RouteRiskStore()
    rows = store.list_active_shipments(frozenset({"in_transit", "scheduled"}))
    assert rows
    first = rows[0]
    assert first["order"]["order_id"].startswith("ORD-")
    assert first["delivery_address"]["city"]


def test_build_model_input_excludes_place() -> None:
    event = {
        "event_id": "usgs#x",
        "event_type": "earthquake",
        "severity": "medium",
        "latitude": 65.0,
        "longitude": -149.0,
        "observed_at": "2026-12-11T00:00:00+00:00",
        "place": "Secret narrative place name",
        "magnitude": 5.2,
    }
    msg = build_model_input(event, [], {}, "v1.0", radius_km=75.0)
    assert "place" not in msg
    assert "Secret narrative" not in msg