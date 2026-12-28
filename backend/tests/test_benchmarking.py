import unittest

from domain.benchmarking import BenchmarkRequest, EvaluationCase
from domain.execution import RunStatus, UsageMetrics
from domain.models import WorkflowDefinition
from services.benchmarking import BenchmarkService, apply_benchmark_evidence, evaluate_output
from services.executor import ExecutionOutcome


class FakeExecutor:
    def __init__(self):
        self.calls = []

    async def execute(self, **kwargs):
        candidate = kwargs["workflow"].nodes[0].configuration["model_candidates"][0]
        self.calls.append((candidate["model"], kwargs["input_text"]))
        return ExecutionOutcome(
            run_id=str(len(self.calls)), status=RunStatus.SUCCEEDED,
            output="correct answer" if candidate["model"] != "bad" else "incorrect",
            usage=UsageMetrics(input_tokens=10, output_tokens=3, latency_ms=50,
                               estimated_cost_usd=candidate["estimated_cost_usd"]),
        )


class BenchmarkTests(unittest.IsolatedAsyncioTestCase):
    def test_evaluation_is_case_and_whitespace_normalized(self):
        case = EvaluationCase(name="case", input_text="question", expected="A B", match="exact")
        self.assertTrue(evaluate_output(" a\n b ", case))
        self.assertFalse(evaluate_output("a b c", case))

    async def test_same_cases_and_measured_quality_constrain_cost_routing(self):
        executor = FakeExecutor()
        request = BenchmarkRequest.model_validate({
            "name": "test", "prompt": "{{input}}",
            "cases": [{"name": "one", "input_text": "first", "expected": "correct answer"},
                      {"name": "two", "input_text": "second", "expected": "correct answer"}],
            "candidates": [{"provider": "openai", "model": "good", "quality_score": 0,
                            "estimated_cost_usd": 0.02, "estimated_latency_seconds": 1},
                           {"provider": "gemini", "model": "bad", "quality_score": 1,
                            "estimated_cost_usd": 0.01, "estimated_latency_seconds": 1}],
            "routing_policy": {"allowed_providers": ["openai", "gemini"], "objective": "cost", "min_quality_score": 0.8},
            "max_total_estimated_cost_usd": 1,
        })
        report = await BenchmarkService(executor).run("user", request)
        self.assertTrue(report.complete)
        self.assertEqual(executor.calls, [("good", "first"), ("good", "second"), ("bad", "first"), ("bad", "second")])
        self.assertEqual(report.recommendation.selected.model, "good")
        self.assertEqual([model.candidate.quality_score for model in report.models], [1, 0])
        self.assertAlmostEqual(report.total_estimated_cost_usd, 0.06)
        workflow = WorkflowDefinition.model_validate({"name": "task", "nodes": [{
            "id": "agent", "kind": "agent", "label": "Agent", "configuration": {"prompt": "{{input}}"},
        }]})
        routed = apply_benchmark_evidence(workflow, report)
        self.assertEqual(routed.nodes[0].configuration["model_candidates"][0]["quality_score"], 1)
        workflow.nodes[0].configuration["prompt"] = "Different task"
        with self.assertRaises(ValueError):
            apply_benchmark_evidence(workflow, report)
