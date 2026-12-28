"""Provider-neutral model gateway contracts.

PydanticAI and any optional provider SDKs will be implementation details behind
this interface. The orchestrator itself owns policies, retries, and telemetry.
"""

from abc import ABC, abstractmethod
from typing import List

from pydantic import BaseModel, Field

from domain.execution import UsageMetrics
from domain.models import Provider


class ModelMessage(BaseModel):
    role: str = Field(pattern="^(system|user|assistant|tool)$")
    content: str = Field(min_length=1, max_length=100_000)


class ModelRequest(BaseModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    messages: List[ModelMessage] = Field(min_length=1)
    temperature: float = Field(default=0.2, ge=0, le=2)


class ModelResponse(BaseModel):
    content: str
    usage: UsageMetrics
    finish_reason: str = "completed"


class ModelGateway(ABC):
    """The only interface the workflow executor will use for model calls."""

    @abstractmethod
    async def generate(self, request: ModelRequest, api_key: str) -> ModelResponse:
        """Generate a model response using an in-memory credential.

        Implementations must not log or retain ``api_key``.
        """
