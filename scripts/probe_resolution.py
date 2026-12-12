"""Call Bedrock resolution for one live event and print raw output + validation verdict."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.matching.config import DEFAULT_CONFIG
from app.resolution.batch import select_links_for_resolution
from app.resolution.client import invoke_resolution
from app.resolution.validate import ResolutionValidationError, validate_resolution_text
from app.storage.dynamodb import RouteRiskStore


def main() -> int:
    store = RouteRiskStore()
    detail = store.get_event_detail(sys.argv[1])
    links, _ = select_links_for_resolution(detail["links"])
    active = {
        s["shipment_id"]: s for s in store.list_active_shipments(DEFAULT_CONFIG.active_statuses)
    }
    ships = {lk["shipment_id"]: active[lk["shipment_id"]] for lk in links if lk["shipment_id"] in active}
    res = invoke_resolution(
        detail["event"],
        links,
        ships,
        rule_version="v1.0",
        radius_km=DEFAULT_CONFIG.radius_for(detail["event"]["severity"]),
    )
    print(res.text)
    print("tokens", res.input_tokens, res.output_tokens, "latency_ms", res.latency_ms)
    try:
        validate_resolution_text(
            res.text,
            allowed_shipment_ids=frozenset(lk["shipment_id"] for lk in links),
        )
        print("VALID")
    except ResolutionValidationError as exc:
        print("INVALID", exc, repr(exc.__cause__))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
