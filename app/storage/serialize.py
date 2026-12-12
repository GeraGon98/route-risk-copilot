"""JSON ↔ DynamoDB attribute helpers."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from boto3.dynamodb.types import TypeSerializer

_SERIALIZER = TypeSerializer()


def to_decimal(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise TypeError("bool is not a number")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, Decimal):
        return value
    raise TypeError(f"expected number, got {type(value).__name__}")


def from_decimal(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [from_decimal(item) for item in value]
    if isinstance(value, dict):
        return {key: from_decimal(item) for key, item in value.items()}
    return value


def prepare_value(value: Any) -> Any:
    if isinstance(value, float):
        return to_decimal(value)
    if isinstance(value, dict):
        return {key: prepare_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [prepare_value(item) for item in value]
    return value


def to_dynamo_item(item: dict[str, Any]) -> dict[str, Any]:
    """Low-level DynamoDB AttributeValue map for transact_write_items."""
    prepared = prepare_value(item)
    return {key: _SERIALIZER.serialize(value) for key, value in prepared.items()}


def hydrate_item(item: dict[str, Any]) -> dict[str, Any]:
    out = from_decimal(item)
    assert isinstance(out, dict)
    out.pop("PK", None)
    out.pop("SK", None)
    out.pop("GSI1PK", None)
    out.pop("GSI1SK", None)
    out.pop("ttl", None)
    return out