"""PydanticAI implementation of the provider-neutral model gateway.

An API key is supplied for one call only. This module neither reads provider
credentials from environment variables nor writes them to telemetry.
"""

from time import perf_counter

import httpx
from anthropic import APIConnectionError as AnthropicConnectionError, AsyncAnthropic
from google.genai import Client as GoogleClient, types as google_types
from openai import APIConnectionError as OpenAIConnectionError, AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.messages import ModelResponse as SDKModelResponse
from pydantic_ai.usage import UsageLimits
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider

from domain.execution import UsageMetrics
from domain.models import Provider
from providers.base import ModelGateway, ModelRequest, ModelResponse


class UnsupportedConversationError(ValueError):
    """Raised until durable multi-turn history is introduced in the executor."""


class PydanticAIModelGateway(ModelGateway):
    """Execute a single-turn model request through PydanticAI.

    The orchestration service owns routing, retries, and fallback. This adapter
    only translates a selected provider/model request into a model call.
    """

    async def generate(self, request: ModelRequest, api_key: str) -> ModelResponse:
        if not api_key or not api_key.strip():
            raise ValueError("A non-empty provider API key is required.")

        system_prompt, user_prompt = _split_single_turn_messages(request)
        model = _create_model(request.provider, request.model, api_key)
        agent = Agent(model=model, system_prompt=system_prompt, retries=0)

        started_at = perf_counter()
        try:
            result = await agent.run(
                user_prompt,
                model_settings={"temperature": request.temperature},
                usage_limits=UsageLimits(request_limit=1),
            )
        except (httpx.TransportError, AnthropicConnectionError, OpenAIConnectionError) as exc:
            raise ConnectionError("Provider connection failed.") from exc
        latency_ms = int((perf_counter() - started_at) * 1000)
        usage = result.usage
        # The SDK's bundled pricing data converts observed tokens to an estimate.
        # Unlisted models use the executor's configured estimate instead.
        try:
            cost = sum(float(message.cost().total_price) for message in result.new_messages()
                       if isinstance(message, SDKModelResponse))
        except (LookupError, ValueError, AssertionError):
            cost = 0.0
        return ModelResponse(
            content=str(result.output),
            usage=UsageMetrics(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                estimated_cost_usd=cost,
                latency_ms=latency_ms,
            ),
        )


def _create_model(provider: Provider, model_name: str, api_key: str):
    if provider == Provider.OPENAI:
        client = AsyncOpenAI(api_key=api_key, max_retries=0)
        return OpenAIChatModel(model_name, provider=OpenAIProvider(openai_client=client))
    if provider == Provider.ANTHROPIC:
        client = AsyncAnthropic(api_key=api_key, max_retries=0)
        return AnthropicModel(model_name, provider=AnthropicProvider(anthropic_client=client))
    if provider == Provider.GEMINI:
        client = GoogleClient(api_key=api_key, vertexai=False, http_options=google_types.HttpOptions(
            retry_options=google_types.HttpRetryOptions(attempts=1),
        ))
        return GoogleModel(model_name, provider=GoogleProvider(client=client))
    raise ValueError(f"Unsupported provider: {provider.value}")


def _split_single_turn_messages(request: ModelRequest) -> tuple[str, str]:
    system_messages = [message.content for message in request.messages if message.role == "system"]
    user_messages = [message.content for message in request.messages if message.role == "user"]
    unsupported = [message.role for message in request.messages if message.role not in {"system", "user"}]

    if unsupported:
        raise UnsupportedConversationError(
            "Assistant and tool history require the upcoming durable conversation executor."
        )
    if not user_messages:
        raise ValueError("A model request requires at least one user message.")
    return "\n\n".join(system_messages), "\n\n".join(user_messages)
