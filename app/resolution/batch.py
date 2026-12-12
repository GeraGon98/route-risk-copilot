"""Batch limits for resolution suggestions."""

from __future__ import annotations

from typing import Any

MAX_ORDERS_PER_BATCH = 10


def select_links_for_resolution(
    links: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    sorted_links = sorted(links, key=lambda row: float(row["distance_km"]))
    if len(sorted_links) <= MAX_ORDERS_PER_BATCH:
        return sorted_links, False
    return sorted_links[:MAX_ORDERS_PER_BATCH], True