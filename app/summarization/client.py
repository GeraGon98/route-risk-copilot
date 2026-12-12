"""Bedrock Runtime converse client (non-streaming, no implicit retries)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.summarization.prompt import build_model_input, system_message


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


def _max_tokens() -> int:
    raw = os.environ.get("BEDROCK_MAX_OUTPUT_TOKENS", "512").strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise BedrockInvokeError("BEDROCK_MAX_OUTPUT_TOKENS must be an integer") from exc
    if value < 32 or value > 4096:
        raise BedrockInvokeError("BEDROCK_MAX_OUTPUT_TOKENS out of range")
    return value


def _client():
    cfg = Config(
        retries={"max_attempts": 0},
        connect_timeout=int(os.environ.get("BEDROCK_CONNECT_TIMEOUT_S", "5")),
        read_timeout=int(os.environ.get("BEDROCK_READ_TIMEOUT_S", "20")),
    )
    return boto3.client("bedrock-runtime", region_name=_region(), config=cfg)


def invoke_summary(
    event: dict[str, Any],
    links: list[dict[str, Any]],
    rule_version: str,
) -> ConverseResult:
    user_text = build_model_input(event, links, rule_version)
    started = time.perf_counter()
    try:
        response = _client().converse(
            modelId=_model_id(),
            system=[{"text": system_message()}],
            messages=[{"role": "user", "content": [{"text": user_text}]}],
            inferenceConfig={"maxTokens": _max_tokens(), "temperature": 0},
        )
    except (ClientError, BotoCoreError) as exc:
        raise BedrockInvokeError(str(exc)) from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    message = response.get("output", {}).get("message", {})
    parts = message.get("content") or []
    text_parts: list[str] = []
    for part in parts:
        if isinstance(part, dict) and part.get("text"):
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