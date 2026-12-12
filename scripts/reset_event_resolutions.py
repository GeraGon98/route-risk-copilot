"""Reset resolution suggestions and human decisions for one event (demo video prep)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import RouteRiskStore, StorageError

MINTO_EVENT_ID = "usgs#aka2026yltogv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Delete DECISION# and RESOLUTION_SUGGEST# for an event; "
            "optionally SUMMARY#; set review_status back to pending."
        )
    )
    parser.add_argument(
        "event_id",
        nargs="?",
        default=MINTO_EVENT_ID,
        help=f"USGS event id (default: Minto fixture {MINTO_EVENT_ID})",
    )
    parser.add_argument("--table", default=None, help="Override TABLE_NAME")
    parser.add_argument(
        "--include-summary",
        action="store_true",
        help="Also delete cached event SUMMARY# (forces new Resumen IA)",
    )
    parser.add_argument(
        "--keep-reviewed",
        action="store_true",
        help="Do not change review_status on the event",
    )
    args = parser.parse_args(argv)
    try:
        counts = RouteRiskStore(table_name=args.table).reset_event_resolution_state(
            args.event_id,
            include_summary=args.include_summary,
            reset_review_status=not args.keep_reviewed,
        )
    except StorageError as exc:
        print(f"reset failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"event_id": args.event_id, **counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())