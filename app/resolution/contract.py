"""Pydantic contract for per-order resolution suggestions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Action = Literal[
    "delay_shipment",
    "alternate_route",
    "safe_stop",
    "contact_customer",
    "no_action",
]

Confidence = Literal["low", "medium", "high"]
DecisionStatus = Literal["decided", "auto_no_action"]


class OrderSuggestion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shipment_id: str = Field(min_length=1)
    recommended_action: Action
    situation: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    alternatives_brief: list[str] = Field(default_factory=list, max_length=2)
    confidence: Confidence = "medium"


DEFAULT_LIMITATIONS = [
    "Datos sintéticos; sin verificación en campo ni condiciones reales de ruta.",
]


class ResolutionPayload(BaseModel):
    suggestions: list[OrderSuggestion] = Field(min_length=1)
    limitations: list[str] = Field(default_factory=lambda: list(DEFAULT_LIMITATIONS))