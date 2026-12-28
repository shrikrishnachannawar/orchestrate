"""Supabase persistence for run, node-attempt, and event telemetry."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from supabase import Client

from domain.execution import (
    ExecutionEvent,
    ExecutionEventType,
    NodeAttemptStatus,
    RunStatus,
    UsageMetrics,
)
from domain.models import Provider
from security import decrypt_api_key, encrypt_api_key


class SupabaseExecutionRepository:
    """Persist workflow configurations, metadata, and encrypted continuation state."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def create_run(
        self,
        *,
        user_id: str,
        workflow_name: str,
        workflow_snapshot: Dict[str, Any],
        routing_policy: Dict[str, Any],
    ) -> str:
        response = (
            self._client.table("execution_runs")
            .insert(
                {
                    "user_id": user_id,
                    "workflow_name": workflow_name,
                    "workflow_snapshot": workflow_snapshot,
                    "routing_policy": routing_policy,
                    "status": RunStatus.QUEUED.value,
                }
            )
            .execute()
        )
        return str(response.data[0]["id"])

    def update_run_status(self, run_id: str, status: RunStatus) -> None:
        values: Dict[str, Any] = {"status": status.value}
        if status == RunStatus.RUNNING:
            values["started_at"] = _utc_now()
        if status in {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}:
            values["completed_at"] = _utc_now()
            values["encrypted_checkpoint"] = None
            values["pending_node_id"] = None
        self._client.table("execution_runs").update(values).eq("id", run_id).execute()

    def pause_run(self, run_id: str, node_id: str, checkpoint: str) -> None:
        response = (
            self._client.table("execution_runs")
            .update({
                "status": RunStatus.WAITING_APPROVAL.value,
                "pending_node_id": node_id,
                "encrypted_checkpoint": encrypt_api_key(checkpoint),
            })
            .eq("id", run_id)
            .eq("status", RunStatus.RUNNING.value)
            .execute()
        )
        if not response.data:
            raise RuntimeError("Unable to persist an approval checkpoint.")

    def claim_waiting_run(self, *, run_id: str, user_id: str, node_id: str) -> str | None:
        # Compare-and-set ensures concurrent approval requests cannot run the same node twice.
        response = (
            self._client.table("execution_runs")
            .update({"status": RunStatus.RUNNING.value})
            .eq("id", run_id)
            .eq("user_id", user_id)
            .eq("status", RunStatus.WAITING_APPROVAL.value)
            .eq("pending_node_id", node_id)
            .execute()
        )
        if not response.data:
            return None
        try:
            return decrypt_api_key(response.data[0]["encrypted_checkpoint"])
        except Exception:
            self.update_run_status(run_id, RunStatus.FAILED)
            raise

    def create_node_attempt(
        self,
        *,
        run_id: str,
        node_id: str,
        attempt_number: int,
        status: NodeAttemptStatus,
        provider: Optional[Provider] = None,
        model: Optional[str] = None,
    ) -> str:
        response = (
            self._client.table("execution_node_attempts")
            .insert(
                {
                    "run_id": run_id,
                    "node_id": node_id,
                    "attempt_number": attempt_number,
                    "status": status.value,
                    "provider": provider.value if provider else None,
                    "model": model,
                    "started_at": _utc_now()
                    if status == NodeAttemptStatus.RUNNING
                    else None,
                }
            )
            .execute()
        )
        return str(response.data[0]["id"])

    def complete_node_attempt(
        self,
        attempt_id: str,
        *,
        status: NodeAttemptStatus,
        usage: Optional[UsageMetrics] = None,
        error_code: Optional[str] = None,
    ) -> None:
        values: Dict[str, Any] = {
            "status": status.value,
            "completed_at": _utc_now(),
            "error_code": error_code,
        }
        if usage:
            values.update(usage.model_dump())
        self._client.table("execution_node_attempts").update(values).eq("id", attempt_id).execute()

    def append_event(
        self,
        *,
        run_id: str,
        event_type: ExecutionEventType,
        node_attempt_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._client.table("execution_events").insert(
            {
                "run_id": run_id,
                "node_attempt_id": node_attempt_id,
                "event_type": event_type.value,
                "data": data or {},
            }
        ).execute()

    def save_benchmark(self, user_id: str, result: dict) -> str:
        response = self._client.table("model_benchmarks").insert({
            "user_id": user_id, "result": result,
        }).execute()
        return str(response.data[0]["id"])

    def get_benchmark(self, user_id: str, benchmark_id: str) -> dict | None:
        response = (self._client.table("model_benchmarks").select("result")
                    .eq("id", benchmark_id).eq("user_id", user_id).limit(1).execute())
        return response.data[0]["result"] if response.data else None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
