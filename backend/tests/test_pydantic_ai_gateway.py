import unittest
from unittest.mock import patch

from pydantic_ai.models.test import TestModel

from domain.models import Provider
from providers.base import ModelMessage, ModelRequest
from providers.pydantic_ai_gateway import (
    PydanticAIModelGateway,
    UnsupportedConversationError,
    _create_model,
    _split_single_turn_messages,
)


class PydanticAIGatewayTests(unittest.TestCase):
    def test_keeps_system_and_user_messages_separate(self) -> None:
        request = ModelRequest(
            provider=Provider.OPENAI,
            model="example-model",
            messages=[
                ModelMessage(role="system", content="Be concise."),
                ModelMessage(role="user", content="Summarize this."),
            ],
        )
        self.assertEqual(_split_single_turn_messages(request), ("Be concise.", "Summarize this."))

    def test_rejects_history_until_the_executor_owns_conversation_state(self) -> None:
        request = ModelRequest(
            provider=Provider.OPENAI,
            model="example-model",
            messages=[ModelMessage(role="assistant", content="Previous answer")],
        )
        with self.assertRaises(UnsupportedConversationError):
            _split_single_turn_messages(request)

    def test_builds_provider_clients_without_network_requests(self) -> None:
        for provider in Provider:
            model = _create_model(provider, "example-model", "test-key")
            self.assertIsNotNone(model)


class OfflineGatewayExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_runs_pydantic_ai_test_model_and_reports_usage(self):
        request = ModelRequest(provider=Provider.OPENAI, model="test-model", messages=[
            ModelMessage(role="system", content="Be concise."),
            ModelMessage(role="user", content="Return a test response."),
        ])
        with patch("providers.pydantic_ai_gateway._create_model", return_value=TestModel(custom_output_text="offline answer")):
            result = await PydanticAIModelGateway().generate(request, "fake-key")
        self.assertEqual(result.content, "offline answer")
        self.assertGreater(result.usage.input_tokens, 0)
        self.assertGreater(result.usage.output_tokens, 0)
