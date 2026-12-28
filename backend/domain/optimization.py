"""Contracts for transparent, rule-based model selection in the first MVP."""

from typing import List

from pydantic import BaseModel, Field

from domain.models import Provider, RoutingPolicy


class ModelCandidate(BaseModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    estimated_cost_usd: float = Field(ge=0, allow_inf_nan=False)
    estimated_latency_seconds: float = Field(ge=0, allow_inf_nan=False)
    quality_score: float = Field(ge=0, le=1)
    available: bool = True


class RouteDecision(BaseModel):
    selected: ModelCandidate
    rejected: List[str] = Field(default_factory=list)
    reason: str


class RoutePreview(BaseModel):
    policy: RoutingPolicy
    candidates: List[ModelCandidate] = Field(min_length=1)
