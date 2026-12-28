"""Run lifecycle service that records every scheduling decision."""

from typing import Protocol

from domain.execution import (
    ExecutionEventType,
    NodeAttemptStatus,
    RunStatus,
    UsageMetrics,
)
from domain.models import Provider
from domain.models import RoutingPolicy, WorkflowDefinition
from services.workflow_compiler import ExecutionPlan, compile_workflow


class ExecutionRepository(Protocol):
    def create_run(self, **kwargs: object) -> str: ...
    def update_run_status(self, run_id: str, status: RunStatus) -> None: ...
    def append_event(self, **kwargs: object) -> None: ...
    def pause_run(self, run_id: str, node_id: str, checkpoint: str) -> None: ...
    def claim_waiting_run(self, *, run_id: str, user_id: str, node_id: str) -> str | None: ...
    def create_node_attempt(
        self,
        *,
        run_id: str,
        node_id: str,
        attempt_number: int,
        status: NodeAttemptStatus,
        provider: Provider | None = None,
        model: str | None = None,
    ) -> str: ...
    def complete_node_attempt(
        self,
        attempt_id: str,
        *,
        status: NodeAttemptStatus,
        usage: UsageMetrics | None = None,
        error_code: str | None = None,
    ) -> None: ...


class ExecutionLifecycle:
    """Creates an auditable short-running workflow execution.

    Node execution itself is deliberately separate; this service is the stable
    foundation for a later in-process executor or durable worker.
    """

    def __init__(self, repository: ExecutionRepository) -> None:
        self._repository = repository

    def start(
        self,
        *,
        user_id: str,
        workflow: WorkflowDefinition,
        routing_policy: RoutingPolicy,
    ) -> tuple[str, ExecutionPlan]:
        plan = compile_workflow(workflow)
        run_id = self._repository.create_run(
            user_id=user_id,
            workflow_name=workflow.name,
            workflow_snapshot=workflow.model_dump(mode="json"),
            routing_policy=routing_policy.model_dump(mode="json"),
        )
        self._repository.append_event(
            run_id=run_id,
            event_type=ExecutionEventType.RUN_CREATED,
            data={"execution_order": plan.ordered_node_ids},
        )
        self._repository.update_run_status(run_id, RunStatus.RUNNING)
        self._repository.append_event(
            run_id=run_id,
            event_type=ExecutionEventType.RUN_STARTED,
            data={"approval_required_nodes": plan.approval_required_node_ids},
        )
        return run_id, plan
