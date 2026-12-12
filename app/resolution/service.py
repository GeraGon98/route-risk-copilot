"""Orchestrate resolution suggestions: cache, reserve, invoke, validate, persist."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.matching.config import DEFAULT_CONFIG
from app.resolution.batch import select_links_for_resolution
from app.resolution.client import invoke_resolution
from app.resolution.fingerprint import compute_resolution_fingerprint
from app.resolution.prompt import RESOLUTION_PROMPT_VERSION
from app.resolution.validate import ResolutionValidationError, validate_resolution_text
from app.storage.dynamodb import (
    QuotaExceededError,
    ResolutionInProgressError,
    RouteRiskStore,
    StorageError,
)
from app.summarization.client import BedrockInvokeError


class NoLinksError(ValueError):
    """Event has no match links."""


class ResolutionGenerationError(Exception):
    """Bedrock or validation failed after retries."""


@dataclass(frozen=True, slots=True)
class ResolutionResult:
    cache_hit: bool
    truncated: bool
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


def _public_resolution(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "suggestions": record.get("suggestions") or [],
        "limitations": record.get("limitations") or [],
        "fingerprint": record.get("fingerprint"),
        "stale": record.get("stale", False),
        "truncated": record.get("truncated", False),
        "model_id": record.get("model_id"),
        "prompt_version": record.get("prompt_version"),
        "rule_version": record.get("rule_version"),
        "latency_ms": record.get("latency_ms"),
        "input_tokens": record.get("input_tokens"),
        "output_tokens": record.get("output_tokens"),
        "created_at": record.get("created_at"),
    }


def suggest_resolutions(
    store: RouteRiskStore,
    event_id: str,
    *,
    request_id: str,
) -> ResolutionResult:
    detail = store.get_event_detail(event_id)
    meta = detail["event"]
    links: list[dict[str, Any]] = detail.get("links") or []
    if not links:
        raise NoLinksError(event_id)

    rule_version = _links_rule_version(links)
    batch_links, truncated = select_links_for_resolution(links)
    fingerprint = compute_resolution_fingerprint(
        rule_version=rule_version,
        severity=str(meta["severity"]),
        links=batch_links,
    )

    cached = store.get_completed_resolution(event_id, rule_version)
    if cached is not None and cached.get("fingerprint") == fingerprint:
        body = _public_resolution({**cached, "stale": False})
        return ResolutionResult(cache_hit=True, truncated=truncated, body=body)

    holder = request_id or str(uuid.uuid4())
    acquired = store.try_acquire_resolution_reservation(event_id, rule_version, holder)
    if not acquired:
        cached = store.get_completed_resolution(event_id, rule_version)
        if cached is not None and cached.get("fingerprint") == fingerprint:
            body = _public_resolution({**cached, "stale": False})
            return ResolutionResult(cache_hit=True, truncated=truncated, body=body)
        raise ResolutionInProgressError(event_id)

    try:
        allowed = frozenset(str(link["shipment_id"]) for link in batch_links)
        severity = str(meta["severity"])
        radius_km = DEFAULT_CONFIG.radius_for(severity)  # type: ignore[arg-type]
        shipments_by_id = _shipments_for_links(store, batch_links)
        attempts = 2 if _allow_retry_validation() else 1
        converse = None
        validated = None

        for attempt in range(attempts):
            store.reserve_bedrock_quota()
            try:
                converse = invoke_resolution(
                    meta,
                    batch_links,
                    shipments_by_id,
                    rule_version=rule_version,
                    radius_km=radius_km,
                )
            except BedrockInvokeError as exc:
                raise ResolutionGenerationError(str(exc)) from exc
            try:
                validated = validate_resolution_text(
                    converse.text,
                    allowed_shipment_ids=allowed,
                )
                break
            except ResolutionValidationError as exc:
                if attempt + 1 >= attempts:
                    raise ResolutionGenerationError("validation_failed") from exc

        if converse is None or validated is None:
            raise ResolutionGenerationError("validation_failed")

        now = datetime.now(UTC)
        record = store.save_completed_resolution(
            event_id,
            rule_version,
            resolution_fields={
                **validated.payload.model_dump(),
                "fingerprint": fingerprint,
                "truncated": truncated,
            },
            fingerprint=fingerprint,
            model_id=_model_id(),
            prompt_version=RESOLUTION_PROMPT_VERSION,
            latency_ms=converse.latency_ms,
            input_tokens=converse.input_tokens,
            output_tokens=converse.output_tokens,
            created_at=now,
            holder_id=holder,
        )
        body = _public_resolution({**record, "stale": False})
        return ResolutionResult(cache_hit=False, truncated=truncated, body=body)
    except (QuotaExceededError, ResolutionGenerationError):
        store.release_resolution_reservation(event_id, rule_version, holder)
        raise
    except Exception:
        store.release_resolution_reservation(event_id, rule_version, holder)
        raise