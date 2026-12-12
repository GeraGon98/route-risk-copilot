"""Match one normalized event and persist (HTTP ingest + SQS consumer)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.ingestion.usgs import NormalizedEvent
from app.matching.config import DEFAULT_CONFIG
from app.matching.rule import match_event
from app.storage.dynamodb import RouteRiskStore, SaveEventOutcome


def process_normalized_event(
    event: NormalizedEvent,
    store: RouteRiskStore,
    *,
    calculated_at: datetime | None = None,
) -> SaveEventOutcome:
    at = calculated_at or datetime.now(UTC)
    shipments = store.list_active_shipments(DEFAULT_CONFIG.active_statuses)
    links = match_event(event, shipments, DEFAULT_CONFIG, at)
    return store.save_event_with_links(event, links, at)