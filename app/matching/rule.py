"""Deterministic matching rule v1 (pure)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.ingestion.usgs import NormalizedEvent
from app.matching.config import (
    MATCH_DESTINATION,
    MATCH_ORIGIN,
    MATCH_ROUTE,
    MatchingConfig,
)
from app.matching.geo import haversine_km


@dataclass(frozen=True, slots=True)
class MatchLink:
    event_id: str
    shipment_id: str
    distance_km: float
    match_reason: str
    rule_version: str
    created_at: datetime

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat()
        return data


def _parse_coords(point: Mapping[str, Any], label: str) -> tuple[float, float]:
    try:
        lat = float(point["latitude"])
        lon = float(point["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} requires numeric latitude and longitude") from exc
    return lat, lon


def _eta_in_window(eta: datetime, observed_at: datetime, window_hours: int) -> bool:
    window_end = observed_at + timedelta(hours=window_hours)
    return observed_at <= eta <= window_end


def _closest_with_reason(
    event: NormalizedEvent,
    shipment: Mapping[str, Any],
) -> tuple[float, str]:
    candidates: list[tuple[float, str]] = []

    origin = shipment.get("origin")
    if isinstance(origin, dict):
        lat, lon = _parse_coords(origin, "origin")
        candidates.append((haversine_km(event.latitude, event.longitude, lat, lon), MATCH_ORIGIN))

    destination = shipment.get("destination")
    if isinstance(destination, dict):
        lat, lon = _parse_coords(destination, "destination")
        candidates.append(
            (haversine_km(event.latitude, event.longitude, lat, lon), MATCH_DESTINATION)
        )

    route_points = shipment.get("route_points")
    if isinstance(route_points, list):
        for idx, point in enumerate(route_points):
            if not isinstance(point, dict):
                continue
            lat, lon = _parse_coords(point, f"route_points[{idx}]")
            candidates.append(
                (haversine_km(event.latitude, event.longitude, lat, lon), MATCH_ROUTE)
            )

    if not candidates:
        raise ValueError("shipment has no origin, destination, or route_points")

    best_distance, best_reason = candidates[0]
    for distance, reason in candidates[1:]:
        if distance < best_distance:
            best_distance, best_reason = distance, reason
    return best_distance, best_reason


def _parse_eta(raw: Any) -> datetime:
    if not isinstance(raw, str):
        raise TypeError("eta must be an ISO-8601 string")
    text = raw.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def match_shipment(
    event: NormalizedEvent,
    shipment: Mapping[str, Any],
    config: MatchingConfig,
    calculated_at: datetime,
) -> MatchLink | None:
    shipment_id = shipment.get("shipment_id")
    if not isinstance(shipment_id, str):
        raise TypeError("shipment_id is required")

    status = shipment.get("status")
    if not isinstance(status, str) or status not in config.active_statuses:
        return None

    if not config.severity_meets_minimum(event.severity):
        return None

    eta = _parse_eta(shipment.get("eta"))
    if not _eta_in_window(eta, event.observed_at, config.eta_window_hours):
        return None

    distance_km, match_reason = _closest_with_reason(event, shipment)
    radius = config.radius_for(event.severity)
    if distance_km > radius:
        return None

    created = calculated_at.astimezone(UTC)
    return MatchLink(
        event_id=event.event_id,
        shipment_id=shipment_id,
        distance_km=distance_km,
        match_reason=match_reason,
        rule_version=config.rule_version,
        created_at=created,
    )


def match_event(
    event: NormalizedEvent,
    shipments: list[Mapping[str, Any]],
    config: MatchingConfig,
    calculated_at: datetime,
) -> list[MatchLink]:
    links: list[MatchLink] = []
    for shipment in shipments:
        link = match_shipment(event, shipment, config, calculated_at)
        if link is not None:
            links.append(link)
    links.sort(key=lambda item: item.shipment_id)
    return links