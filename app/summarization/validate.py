"""Parse and cross-validate model output against stored links."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.summarization.contract import SummaryPayload

_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)
_LIMITATION_LEAK_MARKERS = (
    "allowed_shipment",
    "prompt_version",
    "output_schema",
    "json object",
    "shipment_id values outside",
    "ids permitidos",
    "lista de ids",
    "lista de id",
)
_DEFAULT_LIMITATIONS = (
    "Datos sintéticos de demo; no reflejan condiciones reales de ruta ni infraestructura.",
    "La regla v1.0 solo usa distancia y ETA; no confirma daños ni cierres de vía.",
)


class SummaryValidationError(ValueError):
    """Model output failed schema or cross-checks."""


@dataclass(frozen=True, slots=True)
class ValidatedSummary:
    payload: SummaryPayload
    raw_text: str


def _extract_json(text: str) -> str:
    stripped = text.strip()
    stripped = _JSON_FENCE.sub("", stripped).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        raise SummaryValidationError("no_json_object")
    return stripped[start : end + 1]


def _scrub_limitations(items: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in items:
        text = raw.strip()
        if not text:
            continue
        low = text.lower()
        if any(marker in low for marker in _LIMITATION_LEAK_MARKERS):
            continue
        cleaned.append(text)
    if len(cleaned) < 1:
        cleaned = list(_DEFAULT_LIMITATIONS)
    elif len(cleaned) < 2:
        cleaned.append(_DEFAULT_LIMITATIONS[1])
    return cleaned[:4]


def _coerce_string_list(value: Any) -> Any:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return value


def validate_summary_text(
    text: str,
    *,
    expected_severity: str,
    allowed_shipment_ids: frozenset[str],
) -> ValidatedSummary:
    try:
        raw_json = _extract_json(text)
        data: Any = json.loads(raw_json)
        if isinstance(data, dict):
            data["recommended_review"] = _coerce_string_list(data.get("recommended_review"))
            data["limitations"] = _coerce_string_list(data.get("limitations"))
        payload = SummaryPayload.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise SummaryValidationError("schema_invalid") from exc

    if payload.severity != expected_severity:
        raise SummaryValidationError("severity_mismatch")

    seen: set[str] = set()
    for item in payload.evidence:
        if item.shipment_id in seen:
            raise SummaryValidationError("duplicate_shipment_in_evidence")
        seen.add(item.shipment_id)
        if item.shipment_id not in allowed_shipment_ids:
            raise SummaryValidationError("unknown_shipment_in_evidence")

    if seen != set(allowed_shipment_ids):
        raise SummaryValidationError("incomplete_evidence")

    scrubbed_limits = _scrub_limitations(payload.limitations)
    payload = payload.model_copy(update={"limitations": scrubbed_limits})

    return ValidatedSummary(payload=payload, raw_text=raw_json)