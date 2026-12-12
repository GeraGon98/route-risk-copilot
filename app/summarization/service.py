"""Orchestrate summary generation: quota, reserve, invoke, validate, persist."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.storage.dynamodb import (
    QuotaExceededError,
    RouteRiskStore,
    StorageError,
    SummaryInProgressError,
)
from app.summarization.client import BedrockInvokeError, invoke_summary
from app.summarization.prompt import PROMPT_VERSION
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


def _public_summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "severity": record["severity"],
        "summary": record["summary"],
        "evidence": record["evidence"],
        "recommended_review": record["recommended_review"],
        "limitations": record["limitations"],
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
    cached = store.get_completed_summary(event_id, rule_version)
    if cached is not None:
        return SummaryResult(cache_hit=True, body=_public_summary(cached))

    holder = request_id or str(uuid.uuid4())
    acquired = store.try_acquire_summary_reservation(event_id, rule_version, holder)
    if not acquired:
        cached = store.get_completed_summary(event_id, rule_version)
        if cached is not None:
            return SummaryResult(cache_hit=True, body=_public_summary(cached))
        raise SummaryInProgressError(event_id)

    try:
        allowed = frozenset(str(link["shipment_id"]) for link in links)
        expected_severity = str(meta["severity"])
        attempts = 2 if _allow_retry_validation() else 1
        converse = None
        validated = None

        for attempt in range(attempts):
            store.reserve_bedrock_quota()
            try:
                converse = invoke_summary(meta, links, rule_version)
            except BedrockInvokeError as exc:
                raise SummaryGenerationError(str(exc)) from exc
            try:
                validated = validate_summary_text(
                    converse.text,
                    expected_severity=expected_severity,
                    allowed_shipment_ids=allowed,
                )
                break
            except SummaryValidationError as exc:
                if attempt + 1 >= attempts:
                    raise SummaryGenerationError("validation_failed") from exc

        if converse is None or validated is None:
            raise SummaryGenerationError("validation_failed")

        now = datetime.now(UTC)
        record = store.save_completed_summary(
            event_id,
            rule_version,
            summary_fields=validated.payload.model_dump(),
            model_id=_model_id(),
            prompt_version=PROMPT_VERSION,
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
