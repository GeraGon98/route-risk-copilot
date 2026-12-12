"""DynamoDB storage and ingest idempotency."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from app.api.ingest import run_ingest
from app.ingestion.usgs import normalize_feature
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import match_event
from app.storage.dynamodb import EventNotFoundError, RouteRiskStore
from scripts.seed_shipments import seed
from tests.demo_data import minto_fixture_link_count, shipment_file_rows

_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
EVENT_ID = "usgs#aka2026yltogv"


def _seed_all(dynamodb_table: str) -> None:
    inserted, skipped = seed(_SHIPMENTS, table_name=dynamodb_table)
    assert inserted == shipment_file_rows()
    assert skipped == 0


def test_fixture_ingest_nine_links(dynamodb_table: str) -> None:
    _seed_all(dynamodb_table)
    first = run_ingest("fixture")
    assert first.events_ingested == 1
    assert first.events_duplicate == 0
    expected = minto_fixture_link_count()
    assert first.links_created == expected

    store = RouteRiskStore()
    detail = store.get_event_detail(EVENT_ID)
    assert detail["event"]["link_count"] == expected
    assert len(detail["links"]) == expected


def test_duplicate_ingest_is_noop(dynamodb_table: str) -> None:
    _seed_all(dynamodb_table)
    run_ingest("fixture")
    second = run_ingest("fixture")
    assert second.events_ingested == 0
    assert second.events_duplicate == 1
    assert second.links_created == 0

    store = RouteRiskStore()
    detail = store.get_event_detail(EVENT_ID)
    assert len(detail["links"]) == minto_fixture_link_count()


def test_concurrent_duplicate_only_one_write(dynamodb_table: str) -> None:
    _seed_all(dynamodb_table)
    first = run_ingest("fixture")
    assert first.events_ingested == 1

    def _once() -> str:
        outcome = run_ingest("fixture")
        return "ingested" if outcome.events_ingested else "duplicate"

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: _once(), range(4)))

    assert results.count("ingested") == 0
    assert results.count("duplicate") == 4


def test_review_idempotent(dynamodb_table: str) -> None:
    _seed_all(dynamodb_table)
    run_ingest("fixture")
    store = RouteRiskStore()
    meta1 = store.mark_reviewed(EVENT_ID)
    meta2 = store.mark_reviewed(EVENT_ID)
    assert meta1["review_status"] == "reviewed"
    assert meta2["review_status"] == "reviewed"


def test_review_missing_event(dynamodb_table: str) -> None:
    store = RouteRiskStore()
    try:
        store.mark_reviewed(EVENT_ID)
    except EventNotFoundError:
        return
    raise AssertionError("expected EventNotFoundError")


def test_transaction_item_count_matches_links(dynamodb_table: str) -> None:
    feature = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    event = normalize_feature(feature)
    shipments = json.loads(_SHIPMENTS.read_text(encoding="utf-8"))["shipments"]
    links = match_event(event, shipments, DEFAULT_CONFIG, DEMO_CALCULATED_AT)
    _seed_all(dynamodb_table)
    store = RouteRiskStore()
    outcome = store.save_event_with_links(event, links, datetime.now(UTC))
    assert outcome.status == "ingested"
    assert outcome.link_count == len(links)