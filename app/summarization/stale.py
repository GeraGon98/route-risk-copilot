"""When a stored summary should be treated as outdated."""

from __future__ import annotations

from typing import Any

from app.summarization.fingerprint import compute_summary_fingerprint
from app.summarization.prompt import PROMPT_VERSION


def summary_record_is_stale(
    record: dict[str, Any],
    *,
    rule_version: str,
    severity: str,
    links: list[dict[str, Any]],
) -> bool:
    if record.get("prompt_version") != PROMPT_VERSION:
        return True
    if not str(record.get("event_context") or "").strip():
        return True
    expected_fp = compute_summary_fingerprint(
        rule_version=rule_version,
        severity=severity,
        links=links,
    )
    return record.get("fingerprint") != expected_fp