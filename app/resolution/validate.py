"""Parse and cross-validate resolution model output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.resolution.contract import ResolutionPayload

_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)
_TEXT_MIN = 80
_TEXT_MAX = 700


class ResolutionValidationError(ValueError):
    """Model output failed schema or cross-checks."""


@dataclass(frozen=True, slots=True)
class ValidatedResolution:
    payload: ResolutionPayload
    raw_text: str


def _extract_json(text: str) -> str:
    stripped = text.strip()
    stripped = _JSON_FENCE.sub("", stripped).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        raise ResolutionValidationError("no_json_object")
    return stripped[start : end + 1]


def _as_list(value: Any) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return []


def _normalize(data: Any) -> Any:
    if not isinstance(data, dict):
        return data
    if "limitations" in data:
        data["limitations"] = _as_list(data["limitations"]) or None
        if data["limitations"] is None:
            del data["limitations"]
    for item in data.get("suggestions") or []:
        if not isinstance(item, dict):
            continue
        alts = _as_list(item.get("alternatives_brief"))
        if not alts:
            alts = _as_list(item.get("comparison_with_alternatives"))
        item["alternatives_brief"] = alts[:2]
        conf = item.get("confidence")
        if isinstance(conf, str):
            item["confidence"] = conf.strip().lower()
    return data


def _text_len_ok(value: str) -> bool:
    length = len(value.strip())
    return _TEXT_MIN <= length <= _TEXT_MAX


def validate_resolution_text(
    text: str,
    *,
    allowed_shipment_ids: frozenset[str],
) -> ValidatedResolution:
    try:
        raw_json = _extract_json(text)
        data: Any = _normalize(json.loads(raw_json))
        payload = ResolutionPayload.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ResolutionValidationError("schema_invalid") from exc

    seen: set[str] = set()
    for item in payload.suggestions:
        if item.shipment_id in seen:
            raise ResolutionValidationError("duplicate_shipment")
        seen.add(item.shipment_id)
        if item.shipment_id not in allowed_shipment_ids:
            raise ResolutionValidationError("unknown_shipment")
        if not _text_len_ok(item.situation) or not _text_len_ok(item.rationale):
            raise ResolutionValidationError("text_length")

    if seen != set(allowed_shipment_ids):
        raise ResolutionValidationError("coverage_mismatch")

    return ValidatedResolution(payload=payload, raw_text=raw_json)