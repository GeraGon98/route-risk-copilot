"""Backfill magnitude/place on EVENT META rows from fixture + USGS weekly feed."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]

if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from app.ingestion.usgs import UsgsParseError, normalize_feature, normalize_geojson
from app.ingestion.usgs_fetch import UsgsFetchError, fetch_geojson_from_url
from app.storage.dynamodb import EventNotFoundError, RouteRiskStore, StorageError

_FIXTURE = _ROOT / "data" / "fixtures" / "usgs-ingest-fixture.geojson"
_WEEK_FEED = (
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson"
)


def _labels_from_sources() -> dict[str, tuple[float | None, str | None]]:
    by_id: dict[str, tuple[float | None, str | None]] = {}

    def add_feature(feature: dict[str, Any]) -> None:
        try:
            event = normalize_feature(feature)
        except UsgsParseError:
            return
        by_id[event.event_id] = (event.magnitude, event.place)

    fixture = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    add_feature(fixture)

    try:
        feed = fetch_geojson_from_url(_WEEK_FEED)
    except UsgsFetchError as exc:
        print(f"feed fetch failed (fixture only): {exc}", file=sys.stderr)
        feed = {"type": "FeatureCollection", "features": []}

    for event in normalize_geojson(feed):
        by_id[event.event_id] = (event.magnitude, event.place)

    return by_id


def backfill(table_name: str | None, dry_run: bool) -> tuple[int, int, int]:
    store = RouteRiskStore(table_name=table_name) if table_name else RouteRiskStore()
    labels = _labels_from_sources()
    events = store.list_events(limit=200)
    updated = 0
    skipped = 0
    missing = 0
    for row in events:
        pair = labels.get(row.event_id)
        if pair is None:
            missing += 1
            continue
        magnitude, place = pair
        if row.magnitude == magnitude and row.place == place:
            skipped += 1
            continue
        if dry_run:
            updated += 1
            continue
        try:
            store.update_event_labels(
                row.event_id,
                magnitude=magnitude,
                place=place,
            )
        except EventNotFoundError:
            missing += 1
            continue
        updated += 1
    return updated, skipped, missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill event place/magnitude in DynamoDB")
    parser.add_argument("--table", default=None, help="Override TABLE_NAME")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        updated, skipped, missing = backfill(args.table, args.dry_run)
    except (OSError, StorageError, UsgsParseError) as exc:
        print(f"backfill failed: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "updated": updated,
                "skipped": skipped,
                "missing_source": missing,
                "dry_run": args.dry_run,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())