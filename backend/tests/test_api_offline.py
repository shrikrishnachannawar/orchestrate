import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from domain.execution import RunStatus, UsageMetrics
from main import app, current_user, get_executor, get_supabase_client
from services.executor import ExecutionOutcome


class OfflineExecutor:
    async def execute(self, **kwargs):
        candidate = kwargs["workflow"].nodes[0].configuration["model_candidates"][0]
        return ExecutionOutcome(str(uuid4()), RunStatus.SUCCEEDED, output=candidate["model"],
                                usage=UsageMetrics(input_tokens=5, output_tokens=2, latency_ms=20,
                                                   estimated_cost_usd=0.01))

    async def resolve_approval(self, **kwargs):
        return ExecutionOutcome(kwargs["run_id"], RunStatus.SUCCEEDED if kwargs["approved"] else RunStatus.CANCELLED)


class OfflineAPIInferenceTests(unittest.TestCase):
    def setUp(self):
        self.executor = OfflineExecutor()
        app.dependency_overrides[current_user] = lambda: "test-user"
        app.dependency_overrides[get_supabase_client] = lambda: object()
        app.dependency_overrides[get_executor] = lambda: self.executor
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()

    def test_benchmark_and_evidence_routing_api(self):
        benchmark_id = str(uuid4())
        candidates = [{"provider": "openai", "model": "alpha", "quality_score": 0,
                       "estimated_cost_usd": 0.01, "estimated_latency_seconds": 1},
                      {"provider": "gemini", "model": "beta", "quality_score": 1,
                       "estimated_cost_usd": 0.01, "estimated_latency_seconds": 1}]
        policy = {"allowed_providers": ["openai", "gemini"], "min_quality_score": 1}
        with patch("main.SupabaseExecutionRepository") as repo:
            repo.return_value.save_benchmark.return_value = benchmark_id
            response = self.client.post("/api/benchmarks", json={
                "name": "demo", "prompt": "{{input}}", "candidates": candidates,
                "cases": [{"name": "case", "input_text": "sample", "expected": "alpha", "match": "exact"}],
                "routing_policy": policy, "max_total_estimated_cost_usd": 1,
            })
            self.assertEqual(response.status_code, 200, response.text)
            report = response.json()
            self.assertEqual(report["recommendation"]["selected"]["model"], "alpha")
            repo.return_value.get_benchmark.return_value = report
            run = self.client.post("/api/runs", json={
                "workflow": {"name": "demo", "nodes": [{"id": "agent", "label": "Agent", "kind": "agent",
                                                           "configuration": {"prompt": "{{input}}"}}]},
                "benchmark_id": benchmark_id, "input_text": "another sample", "routing_policy": policy,
            })
            self.assertEqual(run.status_code, 200, run.text)
            self.assertEqual(run.json()["output"], "alpha")
            repo.return_value.get_benchmark.assert_called_with("test-user", benchmark_id)

    def test_approval_api(self):
        run_id = str(uuid4())
        response = self.client.post(f"/api/runs/{run_id}/approval", json={"node_id": "agent", "approved": False})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "cancelled")

    def test_vault_errors_do_not_echo_secrets(self):
        fake_secret = "sb_secret_example_that_must_not_be_returned"
        too_long = fake_secret * 300
        invalid_payload = self.client.post("/api/vault/save-key", json={
            "provider": "gemini", "raw_api_key": too_long,
        })
        self.assertEqual(invalid_payload.status_code, 422)
        self.assertNotIn(fake_secret, invalid_payload.text)

        wrong_credential = self.client.post("/api/vault/save-key", json={
            "provider": "gemini", "raw_api_key": fake_secret,
        })
        self.assertEqual(wrong_credential.status_code, 422)
        self.assertNotIn(fake_secret, wrong_credential.text)

        with patch("main.save_provider_key", side_effect=RuntimeError(fake_secret)):
            error = self.client.post("/api/vault/save-key", json={
                "provider": "gemini", "raw_api_key": "test-provider-key",
            })
        self.assertEqual(error.status_code, 503)
        self.assertNotIn(fake_secret, error.text)
