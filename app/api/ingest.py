"""Ingest orchestration: source → match → DynamoDB."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from app.ingestion.usgs import UsgsParseError, normalize_geojson
from app.ingestion.usgs_fetch import UsgsFetchError, fetch_normalized_live
from app.matching.config import DEFAULT_CONFIG
from app.matching.rule import match_event
from app.storage.dynamodb import RouteRiskStore, StorageError, TransactionTooLargeError

_REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_PATH = _REPO_ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
IngestMode = Literal["fixture", "live"]


@dataclass(frozen=True, slots=True)
class IngestStats:
    mode: IngestMode
    events_ingested: int
    events_duplicate: int
    links_created: int
    ingest_ms: float
    matching_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_fixture_events() -> list[Any]:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return normalize_geojson(payload)


def run_ingest(mode: IngestMode, store: RouteRiskStore | None = None) -> IngestStats:
    table = store or RouteRiskStore()
    max_live = int(os.environ.get("MAX_LIVE_EVENTS", "5"))

    ingest_started = time.perf_counter()
    if mode == "fixture":
        events = _load_fixture_events()
    else:
        events = fetch_normalized_live(max_events=max_live)
    ingest_ms = (time.perf_counter() - ingest_started) * 1000

    shipments = table.list_active_shipments(DEFAULT_CONFIG.active_statuses)
    calculated_at = datetime.now(UTC)

    events_ingested = 0
    events_duplicate = 0
    links_created = 0
    matching_started = time.perf_counter()

    for event in events:
        links = match_event(event, shipments, DEFAULT_CONFIG, calculated_at)
        outcome = table.save_event_with_links(event, links, calculated_at)
        if outcome.status == "ingested":
            events_ingested += 1
            links_created += outcome.link_count
        else:
            events_duplicate += 1

    matching_ms = (time.perf_counter() - matching_started) * 1000
    return IngestStats(
        mode=mode,
        events_ingested=events_ingested,
        events_duplicate=events_duplicate,
        links_created=links_created,
        ingest_ms=ingest_ms,
        matching_ms=matching_ms,
    )


def ingest_error_response(exc: Exception) -> tuple[int, dict[str, Any]]:
    if isinstance(exc, UsgsFetchError | UsgsParseError):
        return 502, {"error": "source_unavailable", "message": str(exc)}
    if isinstance(exc, TransactionTooLargeError):
        return 500, {"error": "transaction_too_large", "message": str(exc)}
    if isinstance(exc, StorageError):
        return 500, {"error": "storage_error", "message": str(exc)}
    return 500, {"error": "internal_error", "message": "unexpected failure"}