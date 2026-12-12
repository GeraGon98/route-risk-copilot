"""Stable fingerprint for resolution suggestion cache invalidation."""

from __future__ import annotations

import hashlib
from typing import Any

from app.resolution.prompt import RESOLUTION_PROMPT_VERSION


def compute_resolution_fingerprint(
    *,
    rule_version: str,
    severity: str,
    links: list[dict[str, Any]],
) -> str:
    parts = [rule_version, severity]
    sorted_links = sorted(links, key=lambda row: str(row.get("shipment_id", "")))
    for link in sorted_links:
        shipment_id = str(link["shipment_id"])
        distance = round(float(link["distance_km"]), 1)
        match_reason = str(link["match_reason"])
        parts.append(f"{shipment_id}:{distance}:{match_reason}")
    parts.append(RESOLUTION_PROMPT_VERSION)
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()