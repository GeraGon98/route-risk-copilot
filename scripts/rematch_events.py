"""Recompute LINK rows for stored events against current active shipments."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import RouteRiskStore, StorageError


def rematch_all(*, table_name: str | None = None) -> dict[str, int | list]:
    store = RouteRiskStore(table_name=table_name) if table_name else RouteRiskStore()
    rows = store.list_events(limit=200)
    per_event: list[dict[str, object]] = []
    total_links = 0
    for row in rows:
        count = store.reconcile_event_links(row.event_id)
        per_event.append({"event_id": row.event_id, "link_count": count})
        total_links += count
    return {"events": len(rows), "links_total": total_links, "by_event": per_event}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Re-match all stored events to active shipments")
    parser.add_argument("--table", default=None, help="Override TABLE_NAME")
    args = parser.parse_args(argv)
    try:
        result = rematch_all(table_name=args.table)
    except StorageError as exc:
        print(f"rematch failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())