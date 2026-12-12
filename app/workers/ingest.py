"""EventBridge-scheduled producer: USGS feed → SQS (no matching here)."""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.ingestion.usgs import NormalizedEvent, UsgsParseError, normalize_feature
from app.ingestion.usgs_fetch import UsgsFetchError, fetch_scheduled_feed_geojson
from app.storage.dynamodb import RouteRiskStore
from app.workers.messages import message_body

logger = logging.getLogger(__name__)
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)


def _queue_url() -> str:
    url = os.environ.get("INGEST_QUEUE_URL", "").strip()
    if not url:
        raise RuntimeError("INGEST_QUEUE_URL is not configured")
    return url


def _max_events() -> int:
    raw = os.environ.get("MAX_SCHEDULED_EVENTS", "20").strip()
    return max(1, int(raw))


def _normalize_feed_lenient(payload: dict[str, Any]) -> tuple[list[NormalizedEvent], int]:
    geo_type = payload.get("type")
    if geo_type == "Feature":
        try:
            return [normalize_feature(payload)], 0
        except UsgsParseError:
            return [], 1
    if geo_type != "FeatureCollection":
        raise UsgsFetchError("expected FeatureCollection from USGS feed")
    features = payload.get("features")
    if not isinstance(features, list):
        raise UsgsFetchError("features must be an array")

    events: list[NormalizedEvent] = []
    skipped = 0
    for item in features:
        if not isinstance(item, dict):
            skipped += 1
            continue
        try:
            events.append(normalize_feature(item))
        except UsgsParseError:
            skipped += 1
    return events, skipped


def run_scheduled_ingest(
    *,
    store: RouteRiskStore | None = None,
    sqs_client: Any | None = None,
) -> dict[str, Any]:
    started = datetime.now(UTC)
    table = store or RouteRiskStore()
    sqs = sqs_client or boto3.client("sqs")
    queue_url = _queue_url()
    cap = _max_events()

    try:
        payload = fetch_scheduled_feed_geojson()
    except UsgsFetchError as exc:
        logger.error(json.dumps({"event": "ingest_poll_failed", "stage": "fetch", "error": str(exc)}))
        raise

    events, malformed = _normalize_feed_lenient(payload)
    capped = len(events) > cap
    if capped:
        events = events[:cap]

    published = 0
    skipped_meta = 0
    send_failures = 0

    for event in events:
        if table.has_event_meta(event.event_id):
            skipped_meta += 1
            continue
        try:
            sqs.send_message(QueueUrl=queue_url, MessageBody=message_body(event))
            published += 1
        except ClientError as exc:
            send_failures += 1
            logger.error(
                json.dumps(
                    {
                        "event": "ingest_publish_failed",
                        "event_id": event.event_id,
                        "error": exc.response.get("Error", {}).get("Code", "ClientError"),
                    }
                )
            )

    result = {
        "event": "ingest_poll",
        "time": started.isoformat(),
        "candidates": len(events),
        "malformed_skipped": malformed,
        "published": published,
        "skipped_existing_meta": skipped_meta,
        "send_failures": send_failures,
        "capped": capped,
        "max_per_run": cap,
    }
    logger.info(json.dumps(result))
    return result


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    del event, context
    try:
        stats = run_scheduled_ingest()
    except UsgsFetchError:
        return {"status": "fetch_failed"}
    except Exception:
        logger.exception("ingest producer failed")
        raise
    return {"status": "ok", **stats}