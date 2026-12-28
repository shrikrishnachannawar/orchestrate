"""Compile and validate workflow graphs without depending on an AI framework."""

from collections import deque
from dataclasses import dataclass
from typing import List

from domain.models import NodeKind, RiskLevel, WorkflowDefinition


class WorkflowCompilationError(ValueError):
    """Raised when a workflow cannot be safely scheduled."""


@dataclass(frozen=True)
class ExecutionPlan:
    ordered_node_ids: List[str]
    approval_required_node_ids: List[str]


def compile_workflow(workflow: WorkflowDefinition) -> ExecutionPlan:
    """Return a deterministic topological execution order for a workflow DAG."""
    node_ids = [node.id for node in workflow.nodes]
    dependents = {node_id: [] for node_id in node_ids}
    in_degree = {node_id: 0 for node_id in node_ids}

    for edge in workflow.edges:
        dependents[edge.source].append(edge.target)
        in_degree[edge.target] += 1

    ready = deque(node_id for node_id in node_ids if in_degree[node_id] == 0)
    ordered_node_ids: List[str] = []
    while ready:
        node_id = ready.popleft()
        ordered_node_ids.append(node_id)
        for dependent in dependents[node_id]:
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                ready.append(dependent)

    if len(ordered_node_ids) != len(node_ids):
        raise WorkflowCompilationError("Workflow contains a cycle.")
    approval_required_node_ids = [
        node.id
        for node in workflow.nodes
        if node.risk_level == RiskLevel.HIGH or node.kind == NodeKind.HUMAN_APPROVAL
    ]
    return ExecutionPlan(
        ordered_node_ids=ordered_node_ids,
        approval_required_node_ids=approval_required_node_ids,
    )
