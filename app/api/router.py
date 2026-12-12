"""HTTP API Lambda handler — Phase 3 routes."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from app.api.ingest import ingest_error_response, run_ingest
from app.ingestion.usgs import UsgsParseError
from app.ingestion.usgs_fetch import UsgsFetchError
from app.matching.config import RULE_VERSION
from app.resolution.prompt import ALLOWED_ACTIONS
from app.resolution.service import NoLinksError as ResolutionNoLinksError
from app.resolution.service import (
    ResolutionGenerationError,
    suggest_resolutions,
)
from app.storage.dynamodb import (
    EventNotFoundError,
    QuotaExceededError,
    ResolutionInProgressError,
    RouteRiskStore,
    StorageError,
    SummaryInProgressError,
    TransactionTooLargeError,
)
from app.summarization.service import (
    NoLinksError,
    SummaryGenerationError,
    generate_event_summary,
)

_VALID_ACTIONS = frozenset(ALLOWED_ACTIONS)

SERVICE_NAME = "route-risk-copilot"
EVENT_ID_PATTERN = re.compile(r"^usgs#[A-Za-z0-9]+$")

JSON_HEADERS = {"content-type": "application/json"}


def build_health_body() -> dict[str, Any]:
    return {
        "status": "ok",
        "rule_version": RULE_VERSION,
        "service": SERVICE_NAME,
        "time": datetime.now(UTC).isoformat(),
    }


def _parse_body(event: dict[str, Any]) -> dict[str, Any] | None:
    raw = event.get("body")
    if raw is None or raw == "":
        return {}
    if event.get("isBase64Encoded"):
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def _json_response(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": JSON_HEADERS,
        "body": json.dumps(payload),
    }


def _request_id(event: dict[str, Any]) -> str:
    ctx = event.get("requestContext") or {}
    return str(ctx.get("requestId") or "")


def _log(event_name: str, event: dict[str, Any], **fields: Any) -> None:
    print(
        json.dumps(
            {
                "event": event_name,
                "request_id": _request_id(event),
                **fields,
            }
        )
    )


def _path_id(event: dict[str, Any]) -> str | None:
    params = event.get("pathParameters") or {}
    raw = params.get("id")
    if not isinstance(raw, str):
        return None
    return raw


def _validate_event_id(event_id: str | None) -> str | None:
    if event_id is None or not EVENT_ID_PATTERN.fullmatch(event_id):
        return None
    return event_id


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    _ = context
    http = event.get("requestContext", {}).get("http", {})
    method = http.get("method", "")
    path = event.get("rawPath") or event.get("path") or ""

    if method == "GET" and path == "/health":
        body = build_health_body()
        _log("health", event, **body)
        return _json_response(200, body)

    if method == "GET" and path == "/shipments":
        store = RouteRiskStore()
        from app.matching.config import DEFAULT_CONFIG

        shipments = store.list_active_shipments(DEFAULT_CONFIG.active_statuses)
        _log("list_shipments", event, count=len(shipments))
        return _json_response(200, {"shipments": shipments, "count": len(shipments)})

    if method == "GET" and path == "/events":
        store = RouteRiskStore()
        events = store.list_events()
        payload = {
            "events": [asdict(item) for item in events],
            "count": len(events),
        }
        _log("list_events", event, count=len(events))
        return _json_response(200, payload)

    if method == "GET" and path.startswith("/events/"):
        store = RouteRiskStore()
        event_id = _validate_event_id(_path_id(event))
        if event_id is None:
            return _json_response(400, {"error": "invalid_event_id"})
        try:
            detail = store.get_event_detail(event_id)
        except EventNotFoundError:
            return _json_response(404, {"error": "not_found"})
        _log("get_event", event, event_id=event_id, links=len(detail.get("links", [])))
        return _json_response(200, detail)

    if method == "POST" and path.endswith("/summary") and path.startswith("/events/"):
        store = RouteRiskStore()
        event_id = _validate_event_id(_path_id(event))
        if event_id is None:
            return _json_response(400, {"error": "invalid_event_id"})
        try:
            outcome = generate_event_summary(
                store,
                event_id,
                request_id=_request_id(event),
            )
        except EventNotFoundError:
            return _json_response(404, {"error": "not_found"})
        except NoLinksError:
            return _json_response(400, {"error": "no_links"})
        except QuotaExceededError:
            return _json_response(429, {"error": "bedrock_daily_quota"})
        except SummaryInProgressError:
            return _json_response(409, {"error": "summary_in_progress", "retryable": True})
        except SummaryGenerationError as exc:
            _log(
                "summary_failed",
                event,
                event_id=event_id,
                reason=str(exc),
                validation=str(getattr(exc, "__cause__", "")) or None,
            )
            return _json_response(502, {"error": "summary_failed"})
        except StorageError as exc:
            return _json_response(500, {"error": "storage_error", "message": str(exc)})
        _log(
            "summary",
            event,
            event_id=event_id,
            cache_hit=outcome.cache_hit,
            model_id=outcome.body.get("model_id"),
            latency_ms=outcome.body.get("latency_ms"),
            input_tokens=outcome.body.get("input_tokens"),
            output_tokens=outcome.body.get("output_tokens"),
        )
        return _json_response(
            200,
            {"cache_hit": outcome.cache_hit, "summary": outcome.body},
        )

    if method == "POST" and path.endswith("/resolutions/suggest") and path.startswith("/events/"):
        store = RouteRiskStore()
        event_id = _validate_event_id(_path_id(event))
        if event_id is None:
            return _json_response(400, {"error": "invalid_event_id"})
        try:
            outcome = suggest_resolutions(
                store,
                event_id,
                request_id=_request_id(event),
            )
        except EventNotFoundError:
            return _json_response(404, {"error": "not_found"})
        except ResolutionNoLinksError:
            return _json_response(400, {"error": "no_links"})
        except QuotaExceededError:
            return _json_response(429, {"error": "bedrock_daily_quota"})
        except ResolutionInProgressError:
            return _json_response(409, {"error": "resolution_in_progress", "retryable": True})
        except ResolutionGenerationError as exc:
            _log(
                "resolution_suggest_failed",
                event,
                event_id=event_id,
                reason=str(exc),
            )
            return _json_response(502, {"error": "resolution_failed"})
        except StorageError as exc:
            return _json_response(500, {"error": "storage_error", "message": str(exc)})
        _log(
            "resolution_suggest",
            event,
            event_id=event_id,
            cache_hit=outcome.cache_hit,
            truncated=outcome.truncated,
            model_id=outcome.body.get("model_id"),
            latency_ms=outcome.body.get("latency_ms"),
            input_tokens=outcome.body.get("input_tokens"),
            output_tokens=outcome.body.get("output_tokens"),
        )
        return _json_response(
            200,
            {
                "cache_hit": outcome.cache_hit,
                "truncated": outcome.truncated,
                "resolutions": outcome.body,
            },
        )

    if method == "POST" and path.endswith("/decisions") and path.startswith("/events/"):
        store = RouteRiskStore()
        event_id = _validate_event_id(_path_id(event))
        if event_id is None:
            return _json_response(400, {"error": "invalid_event_id"})
        body = _parse_body(event)
        if body is None:
            return _json_response(400, {"error": "invalid_json"})
        shipment_id = body.get("shipment_id")
        chosen_action = body.get("chosen_action")
        note = body.get("note")
        if not isinstance(shipment_id, str) or not shipment_id.strip():
            return _json_response(400, {"error": "invalid_shipment_id"})
        if not isinstance(chosen_action, str) or chosen_action not in _VALID_ACTIONS:
            return _json_response(400, {"error": "invalid_action"})
        operator_note = note if isinstance(note, str) and note.strip() else None
        try:
            detail = store.get_event_detail(event_id)
        except EventNotFoundError:
            return _json_response(404, {"error": "not_found"})
        linked = {
            str(link["shipment_id"]) for link in (detail.get("links") or []) if link.get("shipment_id")
        }
        if shipment_id not in linked:
            return _json_response(400, {"error": "shipment_not_linked"})
        suggested_action: str | None = None
        resolutions = detail.get("resolutions")
        if resolutions and not resolutions.get("stale"):
            for row in resolutions.get("suggestions") or []:
                if row.get("shipment_id") == shipment_id:
                    suggested_action = row.get("recommended_action")
                    break
        try:
            decision = store.save_decision(
                event_id,
                shipment_id=shipment_id,
                chosen_action=chosen_action,
                suggested_action=suggested_action,
                operator_note=operator_note,
            )
        except StorageError as exc:
            return _json_response(500, {"error": "storage_error", "message": str(exc)})
        _log(
            "decision",
            event,
            event_id=event_id,
            shipment_id=shipment_id,
            chosen_action=chosen_action,
        )
        return _json_response(200, {"decision": decision})

    if method == "POST" and path.endswith("/review") and path.startswith("/events/"):
        store = RouteRiskStore()
        event_id = _validate_event_id(_path_id(event))
        if event_id is None:
            return _json_response(400, {"error": "invalid_event_id"})
        body = _parse_body(event)
        if body is None:
            return _json_response(400, {"error": "invalid_json"})
        acknowledge = body.get("acknowledge_pending_as_no_action") is True
        pending: list[str] = []
        try:
            detail = store.get_event_detail(event_id)
            links = detail.get("links") or []
            decided_ids = {
                str(row["shipment_id"])
                for row in (detail.get("decisions") or [])
                if row.get("shipment_id")
            }
            pending = sorted(
                str(link["shipment_id"])
                for link in links
                if str(link.get("shipment_id", "")) and str(link["shipment_id"]) not in decided_ids
            )
            if pending and not acknowledge:
                _log(
                    "review_event",
                    event,
                    event_id=event_id,
                    pending_count=len(pending),
                    blocked=True,
                )
                return _json_response(409, {"error": "pending_decisions", "pending": pending})
            if pending and acknowledge:
                suggested_by_id: dict[str, str | None] = {}
                resolutions = detail.get("resolutions")
                if resolutions and not resolutions.get("stale"):
                    for row in resolutions.get("suggestions") or []:
                        sid = row.get("shipment_id")
                        if isinstance(sid, str):
                            suggested_by_id[sid] = row.get("recommended_action")
                store.auto_no_action_for_pending(
                    event_id,
                    pending,
                    suggested_by_id=suggested_by_id,
                )
            meta = store.mark_reviewed(event_id)
        except EventNotFoundError:
            return _json_response(404, {"error": "not_found"})
        except StorageError as exc:
            return _json_response(500, {"error": "storage_error", "message": str(exc)})
        _log(
            "review_event",
            event,
            event_id=event_id,
            pending_ack=acknowledge,
            pending_count=len(pending) if links else 0,
        )
        return _json_response(200, {"event": meta})

    if method == "POST" and path == "/demo/ingest":
        store = RouteRiskStore()
        body = _parse_body(event)
        if body is None:
            return _json_response(400, {"error": "invalid_json"})
        mode = body.get("mode")
        if mode not in ("fixture", "live"):
            return _json_response(400, {"error": "invalid_mode"})
        try:
            stats = run_ingest(mode, store=store)
        except (UsgsFetchError, UsgsParseError, TransactionTooLargeError, StorageError) as exc:
            status, payload = ingest_error_response(exc)
            _log("ingest_failed", event, mode=mode, error=payload.get("error"))
            return _json_response(status, payload)
        result = stats.to_dict()
        _log(
            "ingest",
            event,
            mode=mode,
            events_ingested=stats.events_ingested,
            events_duplicate=stats.events_duplicate,
            links_created=stats.links_created,
            ingest_ms=round(stats.ingest_ms, 2),
            matching_ms=round(stats.matching_ms, 2),
        )
        return _json_response(200, result)

    return _json_response(404, {"error": "not_found"})