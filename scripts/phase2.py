"""Phase 2 CLI: generate synthetic data, demo matching, metrics."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from app.ingestion.usgs import NormalizedEvent, normalize_feature
from app.matching.config import DEFAULT_CONFIG, DEMO_CALCULATED_AT
from app.matching.rule import MatchLink, match_event, match_shipment
from app.synthetic.generate import write_shipments_json

_ROOT = Path(__file__).resolve().parents[1]
_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
_SHIPMENTS = _ROOT / "data" / "synthetic" / "shipments.json"
_LABELED = _ROOT / "data" / "synthetic" / "labeled_cases.json"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _event_from_dict(data: dict[str, Any]) -> NormalizedEvent:
    from datetime import datetime

    observed_raw = data["observed_at"]
    observed_at = datetime.fromisoformat(observed_raw)
    return NormalizedEvent(
        event_id=data["event_id"],
        source="usgs",
        source_url=data["source_url"],
        event_type="earthquake",
        latitude=float(data["latitude"]),
        longitude=float(data["longitude"]),
        observed_at=observed_at,
        severity=data["severity"],
    )


def _shipment_context(shipment: dict[str, Any]) -> dict[str, Any]:
    return {
        "order": shipment.get("order"),
        "customer_id": shipment.get("customer_id"),
        "customer_name": shipment.get("customer_name"),
        "delivery_address": shipment.get("delivery_address"),
    }


def cmd_generate(seed: int) -> int:
    path = write_shipments_json(seed=seed)
    print(f"Wrote {path}")
    return 0


def cmd_demo() -> int:
    feature = _load_json(_FIXTURE)
    event = normalize_feature(feature)
    shipments_payload = _load_json(_SHIPMENTS)
    shipments = shipments_payload["shipments"]
    links = match_event(event, shipments, DEFAULT_CONFIG, DEMO_CALCULATED_AT)

    print(f"Event: {event.event_id} severity={event.severity} observed_at={event.observed_at.isoformat()}")
    print(f"Rule: {DEFAULT_CONFIG.rule_version} | matches: {len(links)}")
    by_id = {item["shipment_id"]: item for item in shipments}
    for link in links:
        print(json.dumps(link.to_dict(), indent=2))
        ctx = _shipment_context(by_id[link.shipment_id])
        print("  commercial_context (does not affect matching):")
        print(json.dumps(ctx, indent=2))
    return 0


def _predict_link(case: dict[str, Any]) -> MatchLink | None:
    event = _event_from_dict(case["event"])
    shipment = case["shipment"]
    calculated_raw = case.get("calculated_at", DEMO_CALCULATED_AT.isoformat())
    from datetime import datetime

    calculated_at = datetime.fromisoformat(calculated_raw)
    return match_shipment(event, shipment, DEFAULT_CONFIG, calculated_at)


def cmd_metrics() -> int:
    payload = _load_json(_LABELED)
    tp = fp = fn = tn = 0
    mismatches: list[str] = []

    for case in payload["cases"]:
        expected = bool(case["expect_match"])
        link = _predict_link(case)
        predicted = link is not None
        if expected and predicted:
            tp += 1
            exp = case.get("expected") or {}
            if exp:
                if link is None:
                    mismatches.append(case["case_id"])
                    continue
                if exp.get("match_reason") and link.match_reason != exp["match_reason"]:
                    mismatches.append(f"{case['case_id']}: reason")
                if "distance_km" in exp:
                    tol = float(case.get("distance_tolerance_km", 1e-6))
                    if abs(link.distance_km - float(exp["distance_km"])) > tol:
                        mismatches.append(f"{case['case_id']}: distance")
        elif expected and not predicted:
            fn += 1
        elif not expected and predicted:
            fp += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0

    print("Labeled set metrics (synthetic demo only — not real-world performance)")
    print(f"  TP={tp} FP={fp} FN={fn} TN={tn}")
    print(f"  precision={precision:.4f} recall={recall:.4f}")
    if mismatches:
        print("  field mismatches:", ", ".join(mismatches))
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="phase2")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Regenerate synthetic shipments.json")
    gen.add_argument("--seed", type=int, default=42)

    sub.add_parser("demo", help="Match Minto fixture against synthetic shipments")
    sub.add_parser("metrics", help="Precision/recall on labeled_cases.json")

    args = parser.parse_args(argv)
    if args.command == "generate":
        return cmd_generate(args.seed)
    if args.command == "demo":
        return cmd_demo()
    if args.command == "metrics":
        return cmd_metrics()
    return 2


if __name__ == "__main__":
    sys.exit(main())