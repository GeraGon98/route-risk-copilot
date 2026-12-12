"""Versioned demo parameters for matching rule v1."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.ingestion.usgs import Severity

RULE_VERSION = "v1.0"
ETA_WINDOW_HOURS = 48
DEMO_CALCULATED_AT = datetime.fromisoformat("2026-12-11T06:00:44.616000+00:00")

MatchReason = str
MATCH_ORIGIN = "ORIGIN_IN_RADIUS"
MATCH_DESTINATION = "DESTINATION_IN_RADIUS"
MATCH_ROUTE = "ROUTE_POINT_IN_RADIUS"

_SEVERITY_ORDER: dict[Severity, int] = {"low": 0, "medium": 1, "high": 2, "critical": 3}


@dataclass(frozen=True, slots=True)
class MatchingConfig:
    rule_version: str
    eta_window_hours: int
    min_severity: Severity
    radius_km_by_severity: dict[Severity, float]
    active_statuses: frozenset[str]

    def radius_for(self, severity: Severity) -> float:
        return self.radius_km_by_severity[severity]

    def severity_meets_minimum(self, severity: Severity) -> bool:
        return _SEVERITY_ORDER[severity] >= _SEVERITY_ORDER[self.min_severity]


DEFAULT_CONFIG = MatchingConfig(
    rule_version=RULE_VERSION,
    eta_window_hours=ETA_WINDOW_HOURS,
    min_severity="medium",
    radius_km_by_severity={
        "low": 75.0,
        "medium": 75.0,
        "high": 150.0,
        "critical": 250.0,
    },
    active_statuses=frozenset({"in_transit", "scheduled"}),
)