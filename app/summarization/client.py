"""Bedrock Runtime converse client (non-streaming, no implicit retries)."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.summarization.prompt import build_model_input, system_message

_TOOL_NAME = "submit_event_summary"

_TOOL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
        "event_context": {"type": "string"},
        "summary": {"type": "string"},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "shipment_id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["shipment_id", "reason"],
            },
        },
        "recommended_review": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "severity",
        "event_context",
        "summary",
        "evidence",
        "recommended_review",
        "limitations",
    ],
}


class BedrockInvokeError(Exception):
    """Bedrock call failed."""


@dataclass(frozen=True, slots=True)
class ConverseResult:
    text: str
    latency_ms: int
    input_tokens: int
    output_tokens: int


def _region() -> str:
    return (
        os.environ.get("AWS_REGION", "").strip()
        or os.environ.get("AWS_DEFAULT_REGION", "").strip()
        or "us-east-2"
    )


def _model_id() -> str:
    model = os.environ.get("BEDROCK_MODEL_ID", "").strip()
    if not model:
        raise BedrockInvokeError("BEDROCK_MODEL_ID is not configured")
    return model


def _max_tokens(profile: str = "summary") -> int:
    if profile == "resolution":
        raw = os.environ.get("BEDROCK_RESOLUTION_MAX_TOKENS", "1800").strip()
        cap = 2048
        default = 1800
    else:
        raw = os.environ.get("BEDROCK_MAX_OUTPUT_TOKENS", "1100").strip()
        cap = 4096
        default = 1100
    try:
        value = int(raw) if raw else default
    except ValueError as exc:
        key = (
            "BEDROCK_RESOLUTION_MAX_TOKENS"
            if profile == "resolution"
            else "BEDROCK_MAX_OUTPUT_TOKENS"
        )
        raise BedrockInvokeError(f"{key} must be an integer") from exc
    if value < 32 or value > cap:
        raise BedrockInvokeError("max_tokens out of range")
    return value


def _client():
    cfg = Config(
        retries={"max_attempts": 0},
        connect_timeout=int(os.environ.get("BEDROCK_CONNECT_TIMEOUT_S", "5")),
        read_timeout=int(os.environ.get("BEDROCK_READ_TIMEOUT_S", "20")),
    )
    return boto3.client("bedrock-runtime", region_name=_region(), config=cfg)


def converse(
    system: str,
    user_text: str,
    *,
    profile: str = "summary",
    temperature: float | None = None,
    tool: dict[str, Any] | None = None,
) -> ConverseResult:
    """Call Converse. With ``tool`` ({name, description, schema}) the model is forced
    to answer through that tool and the tool input is returned as JSON text."""
    if temperature is None:
        temp = 0.2 if profile == "resolution" else 0.0
    else:
        temp = temperature
    kwargs: dict[str, Any] = {
        "modelId": _model_id(),
        "system": [{"text": system}],
        "messages": [{"role": "user", "content": [{"text": user_text}]}],
        "inferenceConfig": {"maxTokens": _max_tokens(profile), "temperature": temp},
    }
    if tool is not None:
        kwargs["toolConfig"] = {
            "tools": [
                {
                    "toolSpec": {
                        "name": tool["name"],
                        "description": tool["description"],
                        "inputSchema": {"json": tool["schema"]},
                    }
                }
            ],
            "toolChoice": {"tool": {"name": tool["name"]}},
        }
    started = time.perf_counter()
    try:
        response = _client().converse(**kwargs)
    except (ClientError, BotoCoreError) as exc:
        raise BedrockInvokeError(str(exc)) from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    message = response.get("output", {}).get("message", {})
    parts = message.get("content") or []
    text_parts: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        tool_use = part.get("toolUse")
        if tool is not None and isinstance(tool_use, dict) and "input" in tool_use:
            text_parts = [json.dumps(tool_use["input"], ensure_ascii=False)]
            break
        if part.get("text"):
            text_parts.append(str(part["text"]))
    text = "\n".join(text_parts).strip()
    if not text:
        raise BedrockInvokeError("empty_model_output")

    usage = response.get("usage") or {}
    return ConverseResult(
        text=text,
        latency_ms=latency_ms,
        input_tokens=int(usage.get("inputTokens") or 0),
        output_tokens=int(usage.get("outputTokens") or 0),
    )


def invoke_summary(
    event: dict[str, Any],
    links: list[dict[str, Any]],
    shipments_by_id: dict[str, dict[str, Any]],
    rule_version: str,
    *,
    radius_km: float,
) -> ConverseResult:
    user_text = build_model_input(
        event,
        links,
        shipments_by_id,
        rule_version,
        radius_km=radius_km,
    )
    return converse(
        system_message(),
        user_text,
        profile="summary",
        temperature=0,
        tool={
            "name": _TOOL_NAME,
            "description": "Entrega el resumen del evento y el impacto en cada embarque enlazado.",
            "schema": _TOOL_SCHEMA,
        },
    )