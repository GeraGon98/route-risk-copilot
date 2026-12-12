"""Load synthetic shipments into DynamoDB (idempotent)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]

if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import RouteRiskStore, StorageError

_DEFAULT_DATA = _ROOT / "data" / "synthetic" / "shipments.json"


def _load_shipments(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    shipments = payload.get("shipments")
    if not isinstance(shipments, list):
        raise TypeError("shipments.json must contain a shipments array")
    if payload.get("synthetic") is not True:
        raise ValueError("expected synthetic=true flag")
    return shipments


def seed(
    path: Path,
    table_name: str | None = None,
    *,
    update_display: bool = False,
    replace_existing: bool = False,
) -> tuple[int, int]:
    store = RouteRiskStore(table_name=table_name) if table_name else RouteRiskStore()
    inserted = 0
    skipped = 0
    for shipment in _load_shipments(path):
        if replace_existing:
            store.put_shipment(shipment)
            inserted += 1
            continue
        if store.put_shipment_if_absent(shipment):
            inserted += 1
        elif update_display:
            store.update_shipment_display(shipment)
            skipped += 1
        else:
            skipped += 1
    return inserted, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed SHIPMENT rows into DynamoDB")
    parser.add_argument(
        "--file",
        type=Path,
        default=_DEFAULT_DATA,
        help="Path to shipments.json",
    )
    parser.add_argument("--table", default=None, help="Override TABLE_NAME env var")
    parser.add_argument(
        "--update-display",
        action="store_true",
        help="Update order/customer/address on existing SHIPMENT rows",
    )
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Overwrite SHIPMENT rows (origin, destination, eta, status, order fields)",
    )
    args = parser.parse_args(argv)

    try:
        inserted, skipped = seed(
            args.file,
            table_name=args.table,
            update_display=args.update_display,
            replace_existing=args.replace_existing,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError, StorageError) as exc:
        print(f"seed failed: {exc}", file=sys.stderr)
        return 1

    print(json.dumps({"inserted": inserted, "skipped": skipped, "file": str(args.file)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())