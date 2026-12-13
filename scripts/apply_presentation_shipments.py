"""Reposition selected shipments near stored events for demo video (then rematch)."""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import EventNotFoundError, RouteRiskStore, StorageError
from app.synthetic.generate import (
    _city_region_from_place,
    _delivery,
    _order,
    _parse_dt,
    _route_for_event_anchor,
)

_ASSIGNMENTS = _ROOT / "data" / "synthetic" / "presentation_assignments.json"


def _load_assignments(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("assignments")
    if not isinstance(rows, list):
        raise TypeError("presentation_assignments.json must contain assignments array")
    return rows


def apply(*, table_name: str | None, assignments_path: Path, seed: int) -> dict[str, int]:
    store = RouteRiskStore(table_name=table_name) if table_name else RouteRiskStore()
    rng = random.Random(seed)
    updated = 0
    skipped = 0
    by_id = {row["shipment_id"]: row for row in store.list_all_shipments_for_seed()}

    for block in _load_assignments(assignments_path):
        event_id = str(block["event_id"])
        shipment_ids = block.get("shipment_ids") or []
        try:
            detail = store.get_event_detail(event_id)
        except EventNotFoundError:
            skipped += len(shipment_ids)
            continue
        meta = detail["event"]
        anchor = {
            "event_id": event_id,
            "latitude": meta["latitude"],
            "longitude": meta["longitude"],
            "observed_at": meta["observed_at"],
            "place": meta.get("place"),
        }
        observed = _parse_dt(str(meta["observed_at"]))

        for sid in shipment_ids:
            sid = str(sid)
            ship = by_id.get(sid)
            if ship is None:
                skipped += 1
                continue
            origin, destination, route_points, route_note = _route_for_event_anchor(anchor, rng)
            city, region = _city_region_from_place(anchor.get("place"))
            eta_hours = rng.randint(8, 40)
            order = ship.get("order") or _order(rng, int(sid.split("-")[-1]))
            delivery = _delivery(rng, city, region)
            row = {
                **ship,
                "status": rng.choice(["in_transit", "scheduled", "in_transit"]),
                "eta": (observed + timedelta(hours=eta_hours)).isoformat(),
                "origin": origin,
                "destination": destination,
                "route_points": route_points,
                "order": order,
                "customer_id": delivery["customer_id"],
                "customer_name": delivery["customer_name"],
                "delivery_address": delivery["delivery_address"],
            }
            if route_note:
                row["route_note"] = route_note
            else:
                row.pop("route_note", None)
            store.put_shipment(row)
            updated += 1

    return {"updated": updated, "skipped": skipped}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Position demo shipments for presentation events")
    parser.add_argument("--table", default=None)
    parser.add_argument(
        "--assignments",
        type=Path,
        default=_ASSIGNMENTS,
        help="JSON with event_id → shipment_ids",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    try:
        stats = apply(
            table_name=args.table,
            assignments_path=args.assignments,
            seed=args.seed,
        )
    except (StorageError, ValueError, OSError) as exc:
        print(f"apply failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())