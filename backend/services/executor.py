"""Short, sequential DAG execution with bounded retries and approval checkpoints."""

import asyncio
import json
import re
from dataclasses import dataclass, field
from time import monotonic
from typing import Protocol

from pydantic import BaseModel, Field

from domain.execution import ExecutionEventType, NodeAttemptStatus, RunStatus, UsageMetrics
from domain.models import NodeKind, Provider, RoutingPolicy, WorkflowDefinition, WorkflowNode
from domain.optimization import ModelCandidate
from providers.base import ModelGateway, ModelMessage, ModelRequest
from services.execution_lifecycle import ExecutionLifecycle, ExecutionRepository
from services.model_router import rank_eligible_models
from services.workflow_compiler import compile_workflow


class ProviderKeyVault(Protocol):
    def get_provider_key(self, *, user_id: str, provider: Provider) -> str: ...


class AgentNodeConfiguration(BaseModel):
    prompt: str = Field(min_length=1, max_length=100_000)
    system_prompt: str = Field(default="", max_length=20_000)
    model_candidates: list[ModelCandidate] = Field(min_length=1, max_length=20)
    max_attempts_per_provider: int = Field(default=2, ge=1, le=3)


class ApprovalConflictError(ValueError):
    """The requested approval is missing, owned by another user, or already resolved."""


class ExecutionBudgetError(RuntimeError):
    """The remaining estimated-cost or active-time budget cannot cover an attempt."""


class ExecutionCheckpoint(BaseModel):
    workflow: WorkflowDefinition
    policy: RoutingPolicy
    input_text: str
    outputs: dict[str, str] = Field(default_factory=dict)
    next_index: int = 0
    usage: UsageMetrics = Field(default_factory=UsageMetrics)
    elapsed_seconds: float = 0
    approval_attempt_id: str | None = None


@dataclass(frozen=True)
class ExecutionOutcome:
    run_id: str
    status: RunStatus
    output: str | None = None
    waiting_for_approval_node_id: str | None = None
    usage: UsageMetrics = field(default_factory=UsageMetrics)
    error_code: str | None = None


class ShortRunExecutor:
    def __init__(self, *, repository: ExecutionRepository, key_vault: ProviderKeyVault,
                 model_gateway: ModelGateway) -> None:
        self._repository = repository
        self._key_vault = key_vault
        self._model_gateway = model_gateway

    async def execute(self, *, user_id: str, workflow: WorkflowDefinition,
                      routing_policy: RoutingPolicy, input_text: str) -> ExecutionOutcome:
        # Validate every node before making any paid call or creating a run.
        plan = compile_workflow(workflow)
        for node in workflow.nodes:
            if node.kind == NodeKind.AGENT:
                config = AgentNodeConfiguration.model_validate(node.configuration)
                if len({(c.provider, c.model) for c in config.model_candidates}) != len(config.model_candidates):
                    raise ValueError("Model candidates must be unique within a node.")
                if not rank_eligible_models(routing_policy, config.model_candidates)[0]:
                    raise ValueError(f"Node '{node.id}' has no eligible model.")
            elif node.kind != NodeKind.HUMAN_APPROVAL:
                raise ValueError(f"Node kind '{node.kind.value}' is not supported yet.")

        run_id, _ = ExecutionLifecycle(self._repository).start(
            user_id=user_id, workflow=workflow, routing_policy=routing_policy
        )
        state = ExecutionCheckpoint(workflow=workflow, policy=routing_policy, input_text=input_text)
        return await self._continue(run_id, user_id, state, plan.ordered_node_ids)

    async def resolve_approval(self, *, run_id: str, user_id: str, node_id: str,
                               approved: bool) -> ExecutionOutcome:
        checkpoint = self._repository.claim_waiting_run(
            run_id=run_id, user_id=user_id, node_id=node_id
        )
        if checkpoint is None:
            raise ApprovalConflictError("No matching pending approval.")
        try:
            state = ExecutionCheckpoint.model_validate_json(checkpoint)
            plan = compile_workflow(state.workflow)
            if plan.ordered_node_ids[state.next_index] != node_id or not state.approval_attempt_id:
                raise RuntimeError("Invalid approval checkpoint.")
            self._repository.complete_node_attempt(
                state.approval_attempt_id,
                status=NodeAttemptStatus.SUCCEEDED if approved else NodeAttemptStatus.SKIPPED,
            )
            self._repository.append_event(
                run_id=run_id, node_attempt_id=state.approval_attempt_id,
                event_type=ExecutionEventType.APPROVAL_RESOLVED,
                data={"node_id": node_id, "approved": approved},
            )
        except Exception as exc:
            self._repository.update_run_status(run_id, RunStatus.FAILED)
            self._repository.append_event(run_id=run_id, event_type=ExecutionEventType.RUN_FAILED,
                                          data={"error_type": type(exc).__name__})
            raise
        if not approved:
            self._repository.update_run_status(run_id, RunStatus.CANCELLED)
            self._repository.append_event(run_id=run_id, event_type=ExecutionEventType.RUN_CANCELLED)
            return ExecutionOutcome(run_id, RunStatus.CANCELLED, usage=state.usage)
        return await self._continue(run_id, user_id, state, plan.ordered_node_ids, approved_node=node_id)

    async def _continue(self, run_id: str, user_id: str, state: ExecutionCheckpoint,
                        order: list[str], approved_node: str | None = None) -> ExecutionOutcome:
        plan = compile_workflow(state.workflow)
        nodes = {node.id: node for node in state.workflow.nodes}
        started = monotonic()
        deadline = started + state.policy.max_latency_seconds - state.elapsed_seconds
        try:
            while state.next_index < len(order):
                node = nodes[order[state.next_index]]
                if monotonic() >= deadline:
                    raise ExecutionBudgetError("Active workflow time limit reached.")
                if node.id in plan.approval_required_node_ids and node.id != approved_node:
                    state.elapsed_seconds += monotonic() - started
                    return self._wait_for_approval(run_id, node, state)
                parent_output = _node_input(state, node.id)
                if node.kind == NodeKind.HUMAN_APPROVAL:
                    state.outputs[node.id] = parent_output
                else:
                    state.outputs[node.id] = await self._execute_node(
                        run_id, user_id, node, state, parent_output, deadline,
                        first_attempt=2 if node.id == approved_node else 1,
                    )
                state.next_index += 1
            self._repository.update_run_status(run_id, RunStatus.SUCCEEDED)
            self._repository.append_event(run_id=run_id, event_type=ExecutionEventType.RUN_COMPLETED)
            sinks = [node_id for node_id in order if not any(e.source == node_id for e in state.workflow.edges)]
            output = _combine_outputs(sinks, state.outputs)
            return ExecutionOutcome(run_id, RunStatus.SUCCEEDED, output=output, usage=state.usage)
        except asyncio.CancelledError:
            self._repository.update_run_status(run_id, RunStatus.CANCELLED)
            self._repository.append_event(run_id=run_id, event_type=ExecutionEventType.RUN_CANCELLED)
            raise
        except Exception as exc:
            self._repository.update_run_status(run_id, RunStatus.FAILED)
            self._repository.append_event(
                run_id=run_id, event_type=ExecutionEventType.RUN_FAILED,
                data={"error_type": type(exc).__name__},
            )
            return ExecutionOutcome(run_id, RunStatus.FAILED, usage=state.usage, error_code=type(exc).__name__)

    def _wait_for_approval(self, run_id: str, node: WorkflowNode,
                           state: ExecutionCheckpoint) -> ExecutionOutcome:
        state.approval_attempt_id = self._repository.create_node_attempt(
            run_id=run_id, node_id=node.id, attempt_number=1,
            status=NodeAttemptStatus.WAITING_APPROVAL,
        )
        self._repository.pause_run(run_id, node.id, state.model_dump_json())
        self._repository.append_event(
            run_id=run_id, node_attempt_id=state.approval_attempt_id,
            event_type=ExecutionEventType.APPROVAL_REQUIRED,
            data={"node_id": node.id, "reason": "Node requires approval."},
        )
        return ExecutionOutcome(run_id, RunStatus.WAITING_APPROVAL,
                                waiting_for_approval_node_id=node.id, usage=state.usage)

    async def _execute_node(self, run_id: str, user_id: str, node: WorkflowNode,
                            state: ExecutionCheckpoint, parent_output: str,
                            deadline: float, first_attempt: int) -> str:
        config = AgentNodeConfiguration.model_validate(node.configuration)
        candidates, _ = rank_eligible_models(state.policy, config.model_candidates)
        if not state.policy.allow_provider_fallback:
            candidates = candidates[:1]
        messages = _messages_for_node(config, state.input_text, parent_output)
        attempt_number = first_attempt
        budget_blocked = False
        for candidate in candidates:
            for _ in range(config.max_attempts_per_provider):
                remaining = deadline - monotonic()
                remaining_cost = state.policy.max_estimated_cost_usd - state.usage.estimated_cost_usd
                if remaining <= 0:
                    raise ExecutionBudgetError("Active workflow time limit reached.")
                if candidate.estimated_cost_usd > remaining_cost + 1e-12 or candidate.estimated_latency_seconds > remaining:
                    budget_blocked = True
                    break
                attempt_id = self._repository.create_node_attempt(
                    run_id=run_id, node_id=node.id, attempt_number=attempt_number,
                    status=NodeAttemptStatus.RUNNING, provider=candidate.provider, model=candidate.model,
                )
                attempt_number += 1
                self._repository.append_event(
                    run_id=run_id, node_attempt_id=attempt_id, event_type=ExecutionEventType.ROUTE_SELECTED,
                    data={"provider": candidate.provider.value, "model": candidate.model,
                          "objective": state.policy.objective, "estimated_cost_usd": candidate.estimated_cost_usd},
                )
                called = False
                attempt_started = monotonic()
                try:
                    api_key = self._key_vault.get_provider_key(user_id=user_id, provider=candidate.provider)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise ExecutionBudgetError("Active workflow time limit reached.")
                    called = True
                    response = await asyncio.wait_for(
                        self._model_gateway.generate(
                            ModelRequest(provider=candidate.provider, model=candidate.model, messages=messages),
                            api_key,
                        ),
                        timeout=remaining,
                    )
                except asyncio.CancelledError:
                    self._record_failure(run_id, attempt_id, "CancelledError", state, candidate, called, attempt_started)
                    raise
                except Exception as exc:
                    self._record_failure(run_id, attempt_id, type(exc).__name__, state, candidate, called, attempt_started)
                    if _retryable(exc):
                        continue
                    if isinstance(exc, LookupError) or _provider_status(exc) in {401, 403, 404}:
                        break
                    raise
                usage = response.usage.model_copy(update={
                    "estimated_cost_usd": response.usage.estimated_cost_usd or candidate.estimated_cost_usd,
                })
                _add_usage(state.usage, usage)
                self._repository.complete_node_attempt(attempt_id, status=NodeAttemptStatus.SUCCEEDED, usage=usage)
                self._repository.append_event(
                    run_id=run_id, node_attempt_id=attempt_id, event_type=ExecutionEventType.NODE_COMPLETED,
                    data={"provider": candidate.provider.value, "model": candidate.model},
                )
                return response.content
        if budget_blocked:
            raise ExecutionBudgetError("No remaining candidate fits the run budget.")
        raise RuntimeError("Node failed after eligible attempts.")

    def _record_failure(self, run_id: str, attempt_id: str, error_code: str,
                        state: ExecutionCheckpoint, candidate: ModelCandidate,
                        called: bool, started: float) -> None:
        usage = UsageMetrics(
            estimated_cost_usd=candidate.estimated_cost_usd if called else 0,
            latency_ms=int((monotonic() - started) * 1000),
        )
        _add_usage(state.usage, usage)
        self._repository.complete_node_attempt(
            attempt_id, status=NodeAttemptStatus.FAILED, usage=usage, error_code=error_code,
        )
        self._repository.append_event(
            run_id=run_id, node_attempt_id=attempt_id, event_type=ExecutionEventType.NODE_FAILED,
            data={"error_type": error_code},
        )


def _provider_status(error: Exception) -> int | None:
    return getattr(error, "status_code", None)


def _retryable(error: Exception) -> bool:
    status = _provider_status(error)
    return isinstance(error, (ConnectionError, TimeoutError)) or status in {408, 429} or (
        isinstance(status, int) and 500 <= status <= 599
    )


def _add_usage(total: UsageMetrics, usage: UsageMetrics) -> None:
    total.input_tokens += usage.input_tokens
    total.output_tokens += usage.output_tokens
    total.estimated_cost_usd += usage.estimated_cost_usd
    total.latency_ms += usage.latency_ms


def _combine_outputs(node_ids: list[str], outputs: dict[str, str]) -> str:
    if len(node_ids) == 1:
        return outputs[node_ids[0]]
    return json.dumps({node_id: outputs[node_id] for node_id in node_ids}, ensure_ascii=False)


def _node_input(state: ExecutionCheckpoint, node_id: str) -> str:
    parents = [edge.source for edge in state.workflow.edges if edge.target == node_id]
    return _combine_outputs(parents, state.outputs) if parents else state.input_text


def _messages_for_node(config: AgentNodeConfiguration, input_text: str,
                       previous_output: str) -> list[ModelMessage]:
    values = {"input": input_text, "previous_output": previous_output}
    prompt = re.sub(r"\{\{(input|previous_output)\}\}", lambda match: values[match[1]], config.prompt)
    messages = [ModelMessage(role="user", content=prompt)]
    if config.system_prompt:
        messages.insert(0, ModelMessage(role="system", content=config.system_prompt))
    return messages
