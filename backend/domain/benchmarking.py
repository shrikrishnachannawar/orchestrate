"""Repeatable evaluation inputs and measured routing evidence."""

from hashlib import sha256
import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from domain.execution import RunStatus, UsageMetrics
from domain.models import RoutingPolicy
from domain.optimization import ModelCandidate, RouteDecision


class EvaluationCase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    input_text: str = Field(min_length=1, max_length=100_000)
    expected: str = Field(min_length=1, max_length=100_000)
    match: Literal["exact", "contains"] = "contains"

    @model_validator(mode="after")
    def validate_expectation(self):
        if not self.expected.strip():
            raise ValueError("Expected output must contain non-whitespace text.")
        return self


class BenchmarkRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=100_000)
    system_prompt: str = Field(default="", max_length=20_000)
    cases: list[EvaluationCase] = Field(min_length=1, max_length=20)
    candidates: list[ModelCandidate] = Field(min_length=2, max_length=10)
    routing_policy: RoutingPolicy
    max_total_estimated_cost_usd: float = Field(gt=0, le=100, allow_inf_nan=False)
    max_total_seconds: int = Field(default=120, ge=1, le=900)

    @model_validator(mode="after")
    def validate_comparison(self):
        if len({(c.provider, c.model) for c in self.candidates}) != len(self.candidates):
            raise ValueError("Benchmark models must be unique.")
        if len({case.name for case in self.cases}) != len(self.cases):
            raise ValueError("Benchmark case names must be unique.")
        if any(c.provider not in self.routing_policy.allowed_providers or not c.available
               for c in self.candidates):
            raise ValueError("Every benchmark candidate must be available and use an allowed provider.")
        if sum(c.estimated_cost_usd * len(self.cases) for c in self.candidates) > self.max_total_estimated_cost_usd:
            raise ValueError("The estimated benchmark cost exceeds its total budget.")
        return self


class CaseResult(BaseModel):
    case_name: str
    run_id: str
    status: RunStatus
    passed: bool
    usage: UsageMetrics


class ModelBenchmarkResult(BaseModel):
    candidate: ModelCandidate
    cases: list[CaseResult]
    success_rate: float
    complete: bool


class BenchmarkResult(BaseModel):
    benchmark_id: str | None = None
    name: str
    task_fingerprint: str
    models: list[ModelBenchmarkResult]
    recommendation: RouteDecision | None = None
    total_estimated_cost_usd: float
    elapsed_seconds: float
    complete: bool


def task_fingerprint(prompt: str, system_prompt: str) -> str:
    """Bind evidence to a specific prompt configuration without saving test content."""
    encoded = json.dumps([prompt, system_prompt], ensure_ascii=False).encode("utf-8")
    return sha256(encoded).hexdigest()
