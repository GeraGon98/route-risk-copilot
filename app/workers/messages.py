"""Versioned SQS payloads between ingest producer and match consumer."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from app.ingestion.usgs import NormalizedEvent

SCHEMA_VERSION = 1


def event_to_message(event: NormalizedEvent) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event.event_id,
        "source": event.source,
        "source_url": event.source_url,
        "event_type": event.event_type,
        "latitude": event.latitude,
        "longitude": event.longitude,
        "observed_at": event.observed_at.astimezone(UTC).isoformat(),
        "severity": event.severity,
    }
    if event.magnitude is not None:
        payload["magnitude"] = event.magnitude
    if event.place is not None:
        payload["place"] = event.place
    return payload


def message_body(event: NormalizedEvent) -> str:
    return json.dumps(event_to_message(event), separators=(",", ":"))


def parse_match_message(raw: str) -> NormalizedEvent:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("message body is not JSON") from exc
    if not isinstance(payload, dict):
        raise TypeError("message body must be an object")
    version = payload.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ValueError(f"unsupported schema_version: {version!r}")

    event_id = payload.get("event_id")
    source = payload.get("source")
    source_url = payload.get("source_url")
    event_type = payload.get("event_type")
    severity = payload.get("severity")
    latitude = payload.get("latitude")
    longitude = payload.get("longitude")
    observed_raw = payload.get("observed_at")

    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("event_id is required")
    if source != "usgs":
        raise ValueError("source must be usgs")
    if not isinstance(source_url, str) or not source_url.strip():
        raise ValueError("source_url is required")
    if event_type != "earthquake":
        raise ValueError("event_type must be earthquake")
    if severity not in ("low", "medium", "high", "critical"):
        raise ValueError("invalid severity")
    if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
        raise TypeError("latitude and longitude must be numbers")
    if not isinstance(observed_raw, str):
        raise TypeError("observed_at is required")
    try:
        observed_at = datetime.fromisoformat(observed_raw)
    except ValueError as exc:
        raise ValueError("observed_at must be ISO-8601") from exc
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=UTC)

    magnitude_raw = payload.get("magnitude")
    magnitude: float | None
    if magnitude_raw is None:
        magnitude = None
    elif isinstance(magnitude_raw, (int, float)):
        magnitude = float(magnitude_raw)
    else:
        raise ValueError("magnitude must be a number when present")

    place_raw = payload.get("place")
    place: str | None
    if place_raw is None:
        place = None
    elif isinstance(place_raw, str):
        place = place_raw.strip()[:120] or None
    else:
        raise ValueError("place must be a string when present")

    return NormalizedEvent(
        event_id=event_id,
        source="usgs",
        source_url=source_url,
        event_type="earthquake",
        latitude=float(latitude),
        longitude=float(longitude),
        observed_at=observed_at,
        severity=severity,  # type: ignore[arg-type]
        magnitude=magnitude,
        place=place,
    )