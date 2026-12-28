import unittest

from domain.models import RoutingPolicy
from domain.optimization import ModelCandidate
from services.model_router import NoEligibleModelError, select_model


class ModelRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = RoutingPolicy.model_validate(
            {
                "allowed_providers": ["openai", "anthropic"],
                "max_estimated_cost_usd": 0.25,
                "max_latency_seconds": 15,
            }
        )

    def test_selects_best_eligible_model_and_explains_rejections(self) -> None:
        decision = select_model(
            self.policy,
            [
                ModelCandidate(
                    provider="openai",
                    model="fast",
                    quality_score=0.7,
                    estimated_cost_usd=0.02,
                    estimated_latency_seconds=2,
                ),
                ModelCandidate(
                    provider="anthropic",
                    model="best",
                    quality_score=0.9,
                    estimated_cost_usd=0.15,
                    estimated_latency_seconds=8,
                ),
                ModelCandidate(
                    provider="gemini",
                    model="blocked",
                    quality_score=1,
                    estimated_cost_usd=0,
                    estimated_latency_seconds=1,
                ),
            ],
        )
        self.assertEqual(decision.selected.model, "best")
        self.assertEqual(len(decision.rejected), 1)

    def test_rejects_when_no_model_is_eligible(self) -> None:
        with self.assertRaises(NoEligibleModelError):
            select_model(
                self.policy,
                [
                    ModelCandidate(
                        provider="gemini",
                        model="blocked",
                        quality_score=1,
                        estimated_cost_usd=0,
                        estimated_latency_seconds=1,
                    )
                ],
            )
