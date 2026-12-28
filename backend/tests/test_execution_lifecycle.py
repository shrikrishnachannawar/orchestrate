import unittest

from domain.execution import ExecutionEventType, RunStatus
from domain.models import RoutingPolicy, WorkflowDefinition
from services.execution_lifecycle import ExecutionLifecycle


class FakeExecutionRepository:
    def __init__(self) -> None:
        self.created_run = None
        self.statuses = []
        self.events = []

    def create_run(self, **kwargs: object) -> str:
        self.created_run = kwargs
        return "run-123"

    def update_run_status(self, run_id: str, status: RunStatus) -> None:
        self.statuses.append((run_id, status))

    def append_event(self, **kwargs: object) -> None:
        self.events.append(kwargs)


class ExecutionLifecycleTests(unittest.TestCase):
    def test_starts_a_run_with_snapshot_and_audit_events(self) -> None:
        repository = FakeExecutionRepository()
        lifecycle = ExecutionLifecycle(repository)
        workflow = WorkflowDefinition.model_validate(
            {
                "name": "Research",
                "nodes": [{"id": "research", "kind": "agent", "label": "Research"}],
            }
        )
        policy = RoutingPolicy.model_validate({"allowed_providers": ["openai"]})

        run_id, plan = lifecycle.start(
            user_id="user-123", workflow=workflow, routing_policy=policy
        )

        self.assertEqual(run_id, "run-123")
        self.assertEqual(plan.ordered_node_ids, ["research"])
        self.assertEqual(repository.created_run["workflow_name"], "Research")
        self.assertEqual(repository.statuses, [("run-123", RunStatus.RUNNING)])
        self.assertEqual(
            [event["event_type"] for event in repository.events],
            [ExecutionEventType.RUN_CREATED, ExecutionEventType.RUN_STARTED],
        )
