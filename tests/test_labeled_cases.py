import json
from pathlib import Path

from app.ingestion.usgs import NormalizedEvent
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import match_shipment

_ROOT = Path(__file__).resolve().parents[1]
_LABELED = _ROOT / "data" / "synthetic" / "labeled_cases.json"


def _event(data: dict) -> NormalizedEvent:
    observed = data["observed_at"].replace("Z", "+00:00")
    from datetime import datetime

    return NormalizedEvent(
        event_id=data["event_id"],
        source="usgs",
        source_url=data["source_url"],
        event_type="earthquake",
        latitude=float(data["latitude"]),
        longitude=float(data["longitude"]),
        observed_at=datetime.fromisoformat(observed),
        severity=data["severity"],
    )


def test_labeled_cases_expected_links() -> None:
    payload = json.loads(_LABELED.read_text(encoding="utf-8"))
    assert len(payload["cases"]) == 18

    for case in payload["cases"]:
        link = match_shipment(
            _event(case["event"]),
            case["shipment"],
            DEFAULT_CONFIG,
            DEMO_CALCULATED_AT,
        )
        expected_match = case["expect_match"]
        if not expected_match:
            assert link is None, case["case_id"]
            continue
        assert link is not None, case["case_id"]
        exp = case["expected"]
        assert link.match_reason == exp["match_reason"]
        tol = float(case.get("distance_tolerance_km", 1e-6))
        assert abs(link.distance_km - float(exp["distance_km"])) <= tol
        assert link.rule_version == DEFAULT_CONFIG.rule_version