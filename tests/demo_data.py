"""Shared counts derived from committed synthetic demo data."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.ingestion.usgs import normalize_feature
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import match_event

_ROOT = Path(__file__).resolve().parents[1]
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
_MINTO_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"


@lru_cache(maxsize=1)
def shipment_file_rows() -> int:
    payload = json.loads(_SHIPMENTS.read_text(encoding="utf-8"))
    return len(payload["shipments"])


@lru_cache(maxsize=1)
def active_shipment_count() -> int:
    payload = json.loads(_SHIPMENTS.read_text(encoding="utf-8"))
    return sum(
        1
        for row in payload["shipments"]
        if row.get("status") in ("in_transit", "scheduled")
    )


@lru_cache(maxsize=1)
def minto_fixture_link_count() -> int:
    feature = json.loads(_MINTO_FIXTURE.read_text(encoding="utf-8"))
    event = normalize_feature(feature)
    shipments = json.loads(_SHIPMENTS.read_text(encoding="utf-8"))["shipments"]
    return len(match_event(event, shipments, DEFAULT_CONFIG, DEMO_CALCULATED_AT))