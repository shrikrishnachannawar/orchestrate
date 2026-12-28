"""Durable execution and telemetry contracts.

These types deliberately contain no provider credentials or raw prompts. They
are safe to persist as run metadata and event payloads.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from domain.models import Provider


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class NodeAttemptStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class ExecutionEventType(str, Enum):
    RUN_CREATED = "run_created"
    RUN_STARTED = "run_started"
    RUN_COMPLETED = "run_completed"
    RUN_FAILED = "run_failed"
    RUN_CANCELLED = "run_cancelled"
    NODE_STARTED = "node_started"
    NODE_COMPLETED = "node_completed"
    NODE_FAILED = "node_failed"
    ROUTE_SELECTED = "route_selected"
    APPROVAL_REQUIRED = "approval_required"
    APPROVAL_RESOLVED = "approval_resolved"


class UsageMetrics(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0, ge=0)
    latency_ms: int = Field(default=0, ge=0)


class ExecutionRun(BaseModel):
    id: UUID
    user_id: UUID
    workflow_name: str
    status: RunStatus
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class NodeAttempt(BaseModel):
    id: UUID
    run_id: UUID
    node_id: str
    attempt_number: int = Field(ge=1)
    status: NodeAttemptStatus
    provider: Optional[Provider] = None
    model: Optional[str] = None
    usage: Optional[UsageMetrics] = None


class ExecutionEvent(BaseModel):
    run_id: UUID
    event_type: ExecutionEventType
    node_attempt_id: Optional[UUID] = None
    data: Dict[str, Any] = Field(default_factory=dict)
