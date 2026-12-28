"""HTTP entry point for the personal AI workflow optimizer."""

from typing import Annotated, Optional
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, SecretStr, ValidationError
from supabase import Client, create_client

from auth import bearer_scheme, get_current_user_id
from config import get_settings
from domain.benchmarking import BenchmarkRequest, BenchmarkResult
from domain.models import Provider, RoutingPolicy, WorkflowDefinition
from domain.optimization import RoutePreview
from providers.pydantic_ai_gateway import PydanticAIModelGateway
from repositories.executions import SupabaseExecutionRepository
from services.executor import ApprovalConflictError, ExecutionOutcome, ShortRunExecutor
from services.benchmarking import BenchmarkService, apply_benchmark_evidence
from services.model_router import NoEligibleModelError, select_model
from services.vault import SupabaseProviderKeyVault, save_provider_key
from services.workflow_compiler import WorkflowCompilationError, compile_workflow


app = FastAPI(title="Intelligent Multi-Agent Orchestration API", version="0.1.0")
settings = get_settings()
supabase: Optional[Client] = (
    create_client(settings.supabase_url, settings.supabase_service_role_key)
    if settings.supabase_configured
    else None
)


class APIKeyPayload(BaseModel):
    provider: Provider
    raw_api_key: SecretStr = Field(..., min_length=1, max_length=10_000)


@app.exception_handler(RequestValidationError)
async def redact_vault_validation_errors(request: Request, exc: RequestValidationError):
    if request.url.path == "/api/vault/save-key":
        # Validation errors can contain the original request value.
        return JSONResponse(status_code=422, content={"detail": "Invalid provider or API key."})
    return await request_validation_exception_handler(request, exc)


class StartRunPayload(BaseModel):
    workflow: WorkflowDefinition
    routing_policy: RoutingPolicy
    input_text: str = Field(..., min_length=1, max_length=100_000)
    benchmark_id: Optional[UUID] = None


class ApprovalPayload(BaseModel):
    node_id: str = Field(min_length=1, max_length=120)
    approved: bool


def get_supabase_client() -> Client:
    if supabase is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Credential storage is not configured.",
        )
    return supabase


def current_user(
    credentials: Annotated[Optional[HTTPAuthorizationCredentials], Depends(bearer_scheme)],
    supabase_client: Annotated[Client, Depends(get_supabase_client)],
) -> str:
    return get_current_user_id(credentials, supabase_client)


@app.get("/")
def health_check() -> dict:
    return {
        "status": "ok",
        "supabase_configured": supabase is not None,
        "encryption_configured": settings.encryption_configured,
    }


@app.post("/api/vault/save-key", status_code=status.HTTP_204_NO_CONTENT)
def save_user_api_key(
    payload: APIKeyPayload,
    user_id: Annotated[str, Depends(current_user)],
    supabase_client: Annotated[Client, Depends(get_supabase_client)],
) -> None:
    try:
        save_provider_key(
            supabase=supabase_client,
            user_id=user_id,
            provider=payload.provider,
            raw_api_key=payload.raw_api_key.get_secret_value(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Enter a valid API key for the selected model provider.") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Credential storage is unavailable.") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the provider credential.",
        ) from exc


@app.post("/api/workflows/validate")
def validate_workflow(workflow: WorkflowDefinition) -> dict:
    """Validate a graph and return its deterministic execution order."""
    try:
        plan = compile_workflow(workflow)
    except WorkflowCompilationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return {
        "valid": True,
        "execution_order": plan.ordered_node_ids,
        "approval_required_nodes": plan.approval_required_node_ids,
    }


@app.post("/api/optimization/route-preview")
def preview_route(request: RoutePreview) -> dict:
    """Explain which configured model would be selected before a run starts."""
    try:
        return select_model(request.policy, request.candidates).model_dump()
    except NoEligibleModelError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def get_executor(supabase_client: Annotated[Client, Depends(get_supabase_client)]) -> ShortRunExecutor:
    return ShortRunExecutor(
        repository=SupabaseExecutionRepository(supabase_client),
        key_vault=SupabaseProviderKeyVault(supabase_client),
        model_gateway=PydanticAIModelGateway(),
    )


@app.post("/api/runs", response_model=ExecutionOutcome)
async def start_short_run(
    payload: StartRunPayload,
    user_id: Annotated[str, Depends(current_user)],
    executor: Annotated[ShortRunExecutor, Depends(get_executor)],
    supabase_client: Annotated[Client, Depends(get_supabase_client)],
) -> ExecutionOutcome:
    """Execute one short workflow or pause it when a high-risk node needs approval."""
    try:
        workflow = payload.workflow
        if payload.benchmark_id:
            stored = SupabaseExecutionRepository(supabase_client).get_benchmark(user_id, str(payload.benchmark_id))
            if stored is None:
                raise HTTPException(status_code=404, detail="Benchmark not found.")
            workflow = apply_benchmark_evidence(workflow, BenchmarkResult.model_validate(stored))
        return await executor.execute(
            user_id=user_id,
            workflow=workflow,
            routing_policy=payload.routing_policy,
            input_text=payload.input_text,
        )
    except HTTPException:
        raise
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid agent configuration.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The workflow could not be completed.",
        ) from exc


@app.post("/api/runs/{run_id}/approval", response_model=ExecutionOutcome)
async def resolve_approval(
    run_id: UUID,
    payload: ApprovalPayload,
    user_id: Annotated[str, Depends(current_user)],
    executor: Annotated[ShortRunExecutor, Depends(get_executor)],
) -> ExecutionOutcome:
    try:
        return await executor.resolve_approval(
            run_id=str(run_id), user_id=user_id, node_id=payload.node_id, approved=payload.approved,
        )
    except ApprovalConflictError as exc:
        raise HTTPException(status_code=409, detail="No matching pending approval.") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to resolve approval.") from exc


@app.post("/api/benchmarks", response_model=BenchmarkResult)
async def run_benchmark(
    payload: BenchmarkRequest,
    user_id: Annotated[str, Depends(current_user)],
    executor: Annotated[ShortRunExecutor, Depends(get_executor)],
    supabase_client: Annotated[Client, Depends(get_supabase_client)],
) -> BenchmarkResult:
    try:
        result = await BenchmarkService(executor).run(user_id, payload)
        result.benchmark_id = SupabaseExecutionRepository(supabase_client).save_benchmark(
            user_id, result.model_dump(mode="json"),
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Unable to complete benchmark.") from exc


@app.get("/api/benchmarks/{benchmark_id}", response_model=BenchmarkResult)
def get_benchmark(
    benchmark_id: UUID,
    user_id: Annotated[str, Depends(current_user)],
    supabase_client: Annotated[Client, Depends(get_supabase_client)],
) -> BenchmarkResult:
    result = SupabaseExecutionRepository(supabase_client).get_benchmark(user_id, str(benchmark_id))
    if result is None:
        raise HTTPException(status_code=404, detail="Benchmark not found.")
    return BenchmarkResult.model_validate({**result, "benchmark_id": str(benchmark_id)})
