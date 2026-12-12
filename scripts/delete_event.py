"""Delete one event (META, LINK#*, SUMMARY#*) from DynamoDB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.storage.dynamodb import RouteRiskStore, StorageError

FIXTURE_ONLY_EVENT_ID = "usgs#aka2026yltogv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Delete stored event rows from DynamoDB")
    parser.add_argument("event_id", nargs="?", default=FIXTURE_ONLY_EVENT_ID)
    parser.add_argument("--table", default=None)
    parser.add_argument(
        "--fixture-default",
        action="store_true",
        help=f"Delete demo fixture event ({FIXTURE_ONLY_EVENT_ID})",
    )
    args = parser.parse_args(argv)
    event_id = FIXTURE_ONLY_EVENT_ID if args.fixture_default else args.event_id
    try:
        deleted = RouteRiskStore(table_name=args.table).delete_event(event_id)
    except StorageError as exc:
        print(f"delete failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"event_id": event_id, "items_deleted": deleted}))
    return 0


if __name__ == "__main__":
    sys.exit(main())