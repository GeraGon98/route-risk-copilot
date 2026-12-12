"""Orchestrate summary generation: quota, reserve, invoke, validate, persist."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.matching.config import DEFAULT_CONFIG
from app.storage.dynamodb import (
    QuotaExceededError,
    RouteRiskStore,
    StorageError,
    SummaryInProgressError,
)
from app.summarization.client import BedrockInvokeError, invoke_summary
from app.summarization.fingerprint import compute_summary_fingerprint
from app.summarization.prompt import PROMPT_VERSION
from app.summarization.stale import summary_record_is_stale
from app.summarization.validate import SummaryValidationError, validate_summary_text


class NoLinksError(ValueError):
    """Event has no match links — nothing to summarize."""


class SummaryGenerationError(Exception):
    """Bedrock or validation failed after retries."""


@dataclass(frozen=True, slots=True)
class SummaryResult:
    cache_hit: bool
    body: dict[str, Any]


def _model_id() -> str:
    return os.environ.get("BEDROCK_MODEL_ID", "").strip() or "unknown"


def _allow_retry_validation() -> bool:
    return os.environ.get("BEDROCK_ALLOW_VALIDATION_RETRY", "true").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _links_rule_version(links: list[dict[str, Any]]) -> str:
    versions = {str(link.get("rule_version", "")) for link in links}
    versions.discard("")
    if len(versions) != 1:
        raise StorageError("inconsistent_rule_version_on_links")
    return next(iter(versions))


def _shipments_for_links(
    store: RouteRiskStore,
    links: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    active = store.list_active_shipments(DEFAULT_CONFIG.active_statuses)
    by_id = {row["shipment_id"]: row for row in active}
    out: dict[str, dict[str, Any]] = {}
    for link in links:
        sid = str(link["shipment_id"])
        if sid in by_id:
            out[sid] = by_id[sid]
    return out


def _enrich_evidence(
    payload: dict[str, Any],
    links: list[dict[str, Any]],
    shipments_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    link_by_id = {str(link["shipment_id"]): link for link in links}
    enriched: list[dict[str, Any]] = []
    for row in payload.get("evidence") or []:
        sid = str(row["shipment_id"])
        link = link_by_id[sid]
        ship = shipments_by_id.get(sid) or {}
        order_id = (ship.get("order") or {}).get("order_id")
        item = {
            "shipment_id": sid,
            "reason": row["reason"],
            "order_id": order_id,
            "distance_km": float(link["distance_km"]),
            "match_reason": str(link["match_reason"]),
        }
        enriched.append(item)
    return enriched


def _public_summary(record: dict[str, Any], *, stale: bool = False) -> dict[str, Any]:
    return {
        "status": record.get("status", "complete"),
        "severity": record["severity"],
        "event_context": record.get("event_context"),
        "summary": record["summary"],
        "evidence": record["evidence"],
        "recommended_review": record["recommended_review"],
        "limitations": record["limitations"],
        "fingerprint": record.get("fingerprint"),
        "stale": stale,
        "model_id": record.get("model_id"),
        "prompt_version": record.get("prompt_version"),
        "rule_version": record.get("rule_version"),
        "latency_ms": record.get("latency_ms"),
        "input_tokens": record.get("input_tokens"),
        "output_tokens": record.get("output_tokens"),
        "created_at": record.get("created_at"),
    }


def generate_event_summary(
    store: RouteRiskStore,
    event_id: str,
    *,
    request_id: str,
) -> SummaryResult:
    detail = store.get_event_detail(event_id)
    meta = detail["event"]
    links: list[dict[str, Any]] = detail.get("links") or []
    if not links:
        raise NoLinksError(event_id)

    rule_version = _links_rule_version(links)
    severity = str(meta["severity"])
    fingerprint = compute_summary_fingerprint(
        rule_version=rule_version,
        severity=severity,
        links=links,
    )
    cached = store.get_completed_summary(event_id, rule_version)
    if cached is not None and not summary_record_is_stale(
        cached,
        rule_version=rule_version,
        severity=severity,
        links=links,
    ):
        return SummaryResult(cache_hit=True, body=_public_summary(cached))
    if cached is not None:
        store.delete_completed_summary(event_id, rule_version)

    holder = request_id or str(uuid.uuid4())
    acquired = store.try_acquire_summary_reservation(event_id, rule_version, holder)
    if not acquired:
        cached = store.get_completed_summary(event_id, rule_version)
        if cached is not None and not summary_record_is_stale(
            cached,
            rule_version=rule_version,
            severity=severity,
            links=links,
        ):
            return SummaryResult(cache_hit=True, body=_public_summary(cached))
        raise SummaryInProgressError(event_id)

    try:
        allowed = frozenset(str(link["shipment_id"]) for link in links)
        radius_km = DEFAULT_CONFIG.radius_for(severity)  # type: ignore[arg-type]
        shipments_by_id = _shipments_for_links(store, links)
        attempts = 2 if _allow_retry_validation() else 1
        converse = None
        validated = None

        for attempt in range(attempts):
            store.reserve_bedrock_quota()
            try:
                converse = invoke_summary(
                    meta,
                    links,
                    shipments_by_id,
                    rule_version,
                    radius_km=radius_km,
                )
            except BedrockInvokeError as exc:
                raise SummaryGenerationError(str(exc)) from exc
            try:
                validated = validate_summary_text(
                    converse.text,
                    expected_severity=severity,
                    allowed_shipment_ids=allowed,
                )
                break
            except SummaryValidationError as exc:
                if attempt + 1 >= attempts:
                    raise SummaryGenerationError("validation_failed") from exc

        if converse is None or validated is None:
            raise SummaryGenerationError("validation_failed")

        payload = validated.payload.model_dump()
        payload["evidence"] = _enrich_evidence(payload, links, shipments_by_id)

        now = datetime.now(UTC)
        record = store.save_completed_summary(
            event_id,
            rule_version,
            summary_fields=payload,
            model_id=_model_id(),
            prompt_version=PROMPT_VERSION,
            fingerprint=fingerprint,
            latency_ms=converse.latency_ms,
            input_tokens=converse.input_tokens,
            output_tokens=converse.output_tokens,
            created_at=now,
            holder_id=holder,
        )
        return SummaryResult(cache_hit=False, body=_public_summary(record))
    except (QuotaExceededError, SummaryGenerationError):
        store.release_summary_reservation(event_id, rule_version, holder)
        raise
    except Exception:
        store.release_summary_reservation(event_id, rule_version, holder)
        raise
