"""Pydantic contract for Bedrock summary output (proposal §7)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["low", "medium", "high", "critical"]


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    shipment_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    order_id: str | None = None
    distance_km: float | None = None
    match_reason: str | None = None


class SummaryPayload(BaseModel):
    severity: Severity
    event_context: str = Field(min_length=60, max_length=1000)
    summary: str = Field(min_length=1)
    evidence: list[EvidenceItem] = Field(min_length=1)
    recommended_review: list[str] = Field(min_length=1)
    limitations: list[str] = Field(min_length=1)