"""Raise DynamoDB ttl on all items to survive judge review window."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import RouteRiskStore, StorageError, _table_name
from app.storage.serialize import to_decimal


def _parse_until(text: str) -> datetime:
    if len(text) == 10:
        parsed = datetime.fromisoformat(f"{text}T23:59:59+00:00")
    else:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return parsed.astimezone(UTC)


def extend_minimum_ttl(*, until: datetime, table_name: str | None = None) -> dict[str, int]:
    store = RouteRiskStore(table_name=table_name) if table_name else RouteRiskStore()
    table = store._table
    minimum = int(until.timestamp())
    updated = 0
    scanned = 0
    exclusive_start: dict[str, Any] | None = None
    while True:
        kwargs: dict[str, Any] = {}
        if exclusive_start is not None:
            kwargs["ExclusiveStartKey"] = exclusive_start
        response = table.scan(**kwargs)
        for raw in response.get("Items", []):
            scanned += 1
            ttl_raw = raw.get("ttl")
            if ttl_raw is None:
                continue
            current = int(ttl_raw)
            if current >= minimum:
                continue
            table.update_item(
                Key={"PK": raw["PK"], "SK": raw["SK"]},
                UpdateExpression="SET #ttl = :ttl",
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={":ttl": to_decimal(minimum)},
            )
            updated += 1
        exclusive_start = response.get("LastEvaluatedKey")
        if exclusive_start is None:
            break
    return {
        "table": table_name or _table_name(),
        "minimum_ttl_epoch": minimum,
        "minimum_expires_utc": until.isoformat(),
        "items_scanned": scanned,
        "items_updated": updated,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bump ttl forward for demo retention")
    parser.add_argument(
        "--until",
        default="2027-01-20",
        help="UTC date (YYYY-MM-DD) or ISO datetime; no item expires before this",
    )
    parser.add_argument("--table", default=None)
    args = parser.parse_args(argv)
    try:
        result = extend_minimum_ttl(until=_parse_until(args.until), table_name=args.table)
    except (StorageError, ValueError) as exc:
        print(f"extend ttl failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())