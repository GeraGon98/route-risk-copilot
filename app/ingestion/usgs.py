"""Pure USGS GeoJSON → normalized event (no I/O)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

Severity = Literal["low", "medium", "high", "critical"]


class UsgsParseError(ValueError):
    """Invalid or unsupported USGS GeoJSON payload."""


@dataclass(frozen=True, slots=True)
class NormalizedEvent:
    event_id: str
    source: Literal["usgs"]
    source_url: str
    event_type: Literal["earthquake"]
    latitude: float
    longitude: float
    observed_at: datetime
    severity: Severity
    magnitude: float | None = None
    place: str | None = None


_MAG_ORDER: dict[Severity, int] = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_PAGER_ALERT: dict[str, Severity] = {
    "green": "low",
    "yellow": "medium",
    "orange": "high",
    "red": "critical",
}


def _severity_from_magnitude(mag: float) -> Severity:
    if mag >= 7.0:
        return "critical"
    if mag >= 6.0:
        return "high"
    if mag >= 4.5:
        return "medium"
    return "low"


def _max_severity(a: Severity, b: Severity) -> Severity:
    return a if _MAG_ORDER[a] >= _MAG_ORDER[b] else b


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UsgsParseError(f"{field} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise UsgsParseError(f"{field} must be finite")
    return number


def _parse_point_coordinates(coords: Any) -> tuple[float, float]:
    if not isinstance(coords, list) or len(coords) < 2:
        raise UsgsParseError("geometry.coordinates must be [lon, lat, depth?]")
    lon = _finite_number(coords[0], "longitude")
    lat = _finite_number(coords[1], "latitude")
    if lat < -90 or lat > 90:
        raise UsgsParseError("latitude out of range")
    if lon < -180 or lon > 180:
        raise UsgsParseError("longitude out of range")
    return lat, lon


def _optional_place(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    trimmed = raw.strip()
    if not trimmed:
        return None
    return trimmed[:120]


def _observed_at_from_ms(time_ms: Any) -> datetime:
    ms = _finite_number(time_ms, "properties.time")
    if ms < 0:
        raise UsgsParseError("properties.time must be non-negative")
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)


def normalize_feature(feature: dict[str, Any]) -> NormalizedEvent:
    if not isinstance(feature, dict):
        raise UsgsParseError("feature must be an object")
    if feature.get("type") != "Feature":
        raise UsgsParseError("expected GeoJSON Feature")
    raw_id = feature.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise UsgsParseError("feature.id is required")

    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise UsgsParseError("geometry must be a Point")
    latitude, longitude = _parse_point_coordinates(geometry.get("coordinates"))

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise UsgsParseError("properties must be an object")

    source_url = properties.get("url")
    if not isinstance(source_url, str) or not source_url.strip():
        raise UsgsParseError("properties.url is required")

    observed_at = _observed_at_from_ms(properties.get("time"))

    mag_raw = properties.get("mag")
    if mag_raw is None:
        raise UsgsParseError("properties.mag is required")
    mag = _finite_number(mag_raw, "properties.mag")
    severity = _severity_from_magnitude(mag)

    alert = properties.get("alert")
    if alert is not None:
        if not isinstance(alert, str):
            raise UsgsParseError("properties.alert must be a string when present")
        pager = _PAGER_ALERT.get(alert.lower())
        if pager is None:
            raise UsgsParseError(f"unsupported PAGER alert: {alert!r}")
        severity = _max_severity(severity, pager)

    place = _optional_place(properties.get("place"))

    return NormalizedEvent(
        event_id=f"usgs#{raw_id}",
        source="usgs",
        source_url=source_url,
        event_type="earthquake",
        latitude=latitude,
        longitude=longitude,
        observed_at=observed_at,
        severity=severity,
        magnitude=mag,
        place=place,
    )


def normalize_geojson(payload: dict[str, Any]) -> list[NormalizedEvent]:
    if not isinstance(payload, dict):
        raise UsgsParseError("payload must be an object")
    geo_type = payload.get("type")
    if geo_type == "Feature":
        return [normalize_feature(payload)]
    if geo_type == "FeatureCollection":
        features = payload.get("features")
        if not isinstance(features, list):
            raise UsgsParseError("features must be an array")
        return [normalize_feature(item) for item in features]
    raise UsgsParseError("expected Feature or FeatureCollection")