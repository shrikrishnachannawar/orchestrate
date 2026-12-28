import asyncio
import unittest

from domain.execution import NodeAttemptStatus, RunStatus, UsageMetrics
from domain.models import RoutingPolicy, WorkflowDefinition
from providers.base import ModelResponse
from services.executor import ApprovalConflictError, ShortRunExecutor


class FakeExecutionRepository:
    def __init__(self) -> None:
        self.statuses = []
        self.events = []
        self.attempts = []
        self.completed_attempts = []
        self.checkpoint = None

    def create_run(self, **kwargs: object) -> str:
        self.run = kwargs
        return "run-123"

    def update_run_status(self, run_id: str, status: RunStatus) -> None:
        self.statuses.append(status)

    def append_event(self, **kwargs: object) -> None:
        self.events.append(kwargs)

    def create_node_attempt(self, **kwargs: object) -> str:
        self.attempts.append(kwargs)
        return f"attempt-{len(self.attempts)}"

    def complete_node_attempt(self, attempt_id: str, **kwargs: object) -> None:
        self.completed_attempts.append((attempt_id, kwargs))

    def pause_run(self, run_id, node_id, checkpoint):
        self.checkpoint = (run_id, self.run["user_id"], node_id, checkpoint)
        self.statuses.append(RunStatus.WAITING_APPROVAL)

    def claim_waiting_run(self, *, run_id, user_id, node_id):
        if self.checkpoint and self.checkpoint[:3] == (run_id, user_id, node_id):
            checkpoint = self.checkpoint[3]
            self.checkpoint = None
            return checkpoint
        return None


class FakeVault:
    def __init__(self) -> None:
        self.providers = []

    def get_provider_key(self, *, user_id: str, provider) -> str:
        self.providers.append(provider.value)
        return f"{provider.value}-key"


class FakeGateway:
    def __init__(self, failing_providers=None) -> None:
        self.failing_providers = failing_providers or set()
        self.requests = []

    async def generate(self, request, api_key: str) -> ModelResponse:
        self.requests.append((request, api_key))
        if request.provider.value in self.failing_providers:
            raise ConnectionError("temporary provider outage")
        return ModelResponse(
            content=f"output from {request.provider.value}",
            usage=UsageMetrics(input_tokens=10, output_tokens=5, latency_ms=20),
        )


def agent_workflow(*, high_risk: bool = False, fallback: bool = False) -> WorkflowDefinition:
    candidates = [
        {
            "provider": "openai",
            "model": "primary",
            "quality_score": 0.9,
            "estimated_cost_usd": 0.01,
            "estimated_latency_seconds": 1,
        }
    ]
    if fallback:
        candidates.append(
            {
                "provider": "anthropic",
                "model": "fallback",
                "quality_score": 0.8,
                "estimated_cost_usd": 0.02,
                "estimated_latency_seconds": 2,
            }
        )
    return WorkflowDefinition.model_validate(
        {
            "name": "Short run",
            "nodes": [
                {
                    "id": "agent",
                    "kind": "agent",
                    "label": "Agent",
                    "risk_level": "high" if high_risk else "low",
                    "configuration": {
                        "prompt": "Process: {{input}}",
                        "system_prompt": "Be concise.",
                        "model_candidates": candidates,
                        "max_attempts_per_provider": 1,
                    },
                }
            ],
        }
    )


class ShortRunExecutorTests(unittest.IsolatedAsyncioTestCase):
    def make_executor(self, gateway: FakeGateway):
        self.repository = FakeExecutionRepository()
        self.vault = FakeVault()
        return ShortRunExecutor(
            repository=self.repository,
            key_vault=self.vault,
            model_gateway=gateway,
        )

    async def test_executes_a_low_risk_node_and_records_usage(self) -> None:
        gateway = FakeGateway()
        executor = self.make_executor(gateway)
        outcome = await executor.execute(
            user_id="user-123",
            workflow=agent_workflow(),
            routing_policy=RoutingPolicy(allowed_providers=["openai"]),
            input_text="source document",
        )
        self.assertEqual(outcome.status, RunStatus.SUCCEEDED)
        self.assertEqual(outcome.output, "output from openai")
        self.assertEqual(self.vault.providers, ["openai"])
        self.assertEqual(self.repository.attempts[0]["attempt_number"], 1)
        self.assertEqual(self.repository.completed_attempts[0][1]["status"], NodeAttemptStatus.SUCCEEDED)

    async def test_pauses_before_a_high_risk_node(self) -> None:
        gateway = FakeGateway()
        executor = self.make_executor(gateway)
        outcome = await executor.execute(
            user_id="user-123",
            workflow=agent_workflow(high_risk=True),
            routing_policy=RoutingPolicy(allowed_providers=["openai"]),
            input_text="source document",
        )
        self.assertEqual(outcome.status, RunStatus.WAITING_APPROVAL)
        self.assertEqual(outcome.waiting_for_approval_node_id, "agent")
        self.assertEqual(self.vault.providers, [])
        self.assertEqual(self.repository.attempts[0]["status"], NodeAttemptStatus.WAITING_APPROVAL)

    async def test_uses_provider_fallback_after_a_failed_primary(self) -> None:
        gateway = FakeGateway(failing_providers={"openai"})
        executor = self.make_executor(gateway)
        outcome = await executor.execute(
            user_id="user-123",
            workflow=agent_workflow(fallback=True),
            routing_policy=RoutingPolicy(allowed_providers=["openai", "anthropic"]),
            input_text="source document",
        )
        self.assertEqual(outcome.status, RunStatus.SUCCEEDED)
        self.assertEqual(outcome.output, "output from anthropic")
        self.assertEqual(self.vault.providers, ["openai", "anthropic"])
        self.assertEqual([a["attempt_number"] for a in self.repository.attempts], [1, 2])
        self.assertEqual(self.repository.completed_attempts[0][1]["status"], NodeAttemptStatus.FAILED)

    async def test_approval_is_owned_single_use_and_resumes(self):
        gateway = FakeGateway()
        executor = self.make_executor(gateway)
        await executor.execute(user_id="user-123", workflow=agent_workflow(high_risk=True),
                               routing_policy=RoutingPolicy(allowed_providers=["openai"]), input_text="source")
        with self.assertRaises(ApprovalConflictError):
            await executor.resolve_approval(run_id="run-123", user_id="other", node_id="agent", approved=True)
        outcome = await executor.resolve_approval(run_id="run-123", user_id="user-123", node_id="agent", approved=True)
        self.assertEqual(outcome.status, RunStatus.SUCCEEDED)
        self.assertEqual([a["attempt_number"] for a in self.repository.attempts], [1, 2])
        with self.assertRaises(ApprovalConflictError):
            await executor.resolve_approval(run_id="run-123", user_id="user-123", node_id="agent", approved=True)
        self.assertEqual(len(gateway.requests), 1)

    async def test_denial_cancels_without_provider_call(self):
        gateway = FakeGateway()
        executor = self.make_executor(gateway)
        await executor.execute(user_id="user-123", workflow=agent_workflow(high_risk=True),
                               routing_policy=RoutingPolicy(allowed_providers=["openai"]), input_text="source")
        outcome = await executor.resolve_approval(run_id="run-123", user_id="user-123", node_id="agent", approved=False)
        self.assertEqual(outcome.status, RunStatus.CANCELLED)
        self.assertEqual(gateway.requests, [])

    async def test_budget_includes_failed_calls_and_fallback(self):
        gateway = FakeGateway(failing_providers={"openai"})
        executor = self.make_executor(gateway)
        outcome = await executor.execute(
            user_id="user-123", workflow=agent_workflow(fallback=True),
            routing_policy=RoutingPolicy(allowed_providers=["openai", "anthropic"], max_estimated_cost_usd=0.02),
            input_text="source",
        )
        self.assertEqual(outcome.status, RunStatus.FAILED)
        self.assertEqual(outcome.error_code, "ExecutionBudgetError")
        self.assertEqual(len(gateway.requests), 1)

    async def test_dag_passes_only_direct_parent_outputs(self):
        gateway = FakeGateway()
        executor = self.make_executor(gateway)
        workflow = agent_workflow()
        prototype = workflow.nodes[0]
        data = workflow.model_dump()
        data["nodes"] = [
            prototype.model_copy(update={"id": node_id, "configuration": {
                **prototype.configuration, "prompt": "Source: {{input}}; prior: {{previous_output}}",
            }}).model_dump() for node_id in ["a", "b", "c"]
        ]
        data["edges"] = [{"source": "a", "target": "c"}]
        outcome = await executor.execute(user_id="user-123", workflow=WorkflowDefinition.model_validate(data),
                                         routing_policy=RoutingPolicy(allowed_providers=["openai"]), input_text="original")
        self.assertEqual(outcome.status, RunStatus.SUCCEEDED)
        prompts = [request.messages[-1].content for request, _ in gateway.requests]
        self.assertEqual(prompts, ["Source: original; prior: original", "Source: original; prior: original",
                                   "Source: original; prior: output from openai"])

    async def test_non_transient_error_is_not_retried(self):
        class InvalidGateway(FakeGateway):
            async def generate(self, request, api_key):
                self.requests.append(request)
                raise ValueError("Invalid configuration")

        gateway = InvalidGateway()
        executor = self.make_executor(gateway)
        workflow = agent_workflow(fallback=True)
        workflow.nodes[0].configuration["max_attempts_per_provider"] = 3
        outcome = await executor.execute(user_id="user-123", workflow=workflow,
            routing_policy=RoutingPolicy(allowed_providers=["openai", "anthropic"]), input_text="source")
        self.assertEqual(outcome.status, RunStatus.FAILED)
        self.assertEqual(len(gateway.requests), 1)

    async def test_provider_timeout_is_bounded(self):
        class SlowGateway(FakeGateway):
            async def generate(self, request, api_key):
                self.requests.append(request)
                await asyncio.sleep(10)

        gateway = SlowGateway()
        executor = self.make_executor(gateway)
        workflow = agent_workflow()
        workflow.nodes[0].configuration["model_candidates"][0]["estimated_latency_seconds"] = 0
        outcome = await executor.execute(user_id="user-123", workflow=workflow,
            routing_policy=RoutingPolicy(allowed_providers=["openai"], max_latency_seconds=1), input_text="source")
        self.assertEqual(outcome.status, RunStatus.FAILED)
        self.assertEqual(len(gateway.requests), 1)
        self.assertEqual(self.repository.completed_attempts[0][1]["error_code"], "TimeoutError")
