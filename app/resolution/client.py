"""Bedrock invoke for resolution batch (forced tool use for structured JSON)."""

from __future__ import annotations

from typing import Any

from app.resolution.prompt import ALLOWED_ACTIONS, build_model_input, system_message
from app.summarization.client import ConverseResult, converse

_TOOL_NAME = "submit_resolutions"

_TOOL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shipment_id": {"type": "string"},
                    "recommended_action": {"type": "string", "enum": list(ALLOWED_ACTIONS)},
                    "situation": {"type": "string"},
                    "rationale": {"type": "string"},
                    "alternatives_brief": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 2,
                    },
                    "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                },
                "required": [
                    "shipment_id",
                    "recommended_action",
                    "situation",
                    "rationale",
                    "alternatives_brief",
                    "confidence",
                ],
            },
        },
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["suggestions", "limitations"],
}


def invoke_resolution(
    event: dict[str, Any],
    links: list[dict[str, Any]],
    shipments_by_id: dict[str, dict[str, Any]],
    *,
    rule_version: str,
    radius_km: float,
) -> ConverseResult:
    user_text = build_model_input(
        event,
        links,
        shipments_by_id,
        rule_version=rule_version,
        radius_km=radius_km,
    )
    return converse(
        system_message(),
        user_text,
        profile="resolution",
        tool={
            "name": _TOOL_NAME,
            "description": "Entrega una sugerencia de resolución por cada orden afectada.",
            "schema": _TOOL_SCHEMA,
        },
    )
