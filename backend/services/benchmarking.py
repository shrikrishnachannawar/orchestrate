"""Compare identical test cases with the same executor and telemetry."""

from time import monotonic

from domain.benchmarking import BenchmarkRequest, BenchmarkResult, CaseResult, EvaluationCase, ModelBenchmarkResult, task_fingerprint
from domain.execution import RunStatus
from domain.models import NodeKind, RoutingPolicy, WorkflowDefinition
from services.executor import ShortRunExecutor
from services.model_router import NoEligibleModelError, select_model


def evaluate_output(output: str, case: EvaluationCase) -> bool:
    actual = " ".join(output.casefold().split())
    expected = " ".join(case.expected.casefold().split())
    return actual == expected if case.match == "exact" else expected in actual


class BenchmarkService:
    def __init__(self, executor: ShortRunExecutor) -> None:
        self._executor = executor

    async def run(self, user_id: str, request: BenchmarkRequest) -> BenchmarkResult:
        started = monotonic()
        spent = 0.0
        results = []
        for candidate in request.candidates:
            cases = []
            workflow = WorkflowDefinition.model_validate({
                "name": request.name,
                "nodes": [{
                    "id": "benchmark", "kind": "agent", "label": "Benchmark agent",
                    "configuration": {
                        "prompt": request.prompt,
                        "system_prompt": request.system_prompt,
                        "model_candidates": [candidate.model_dump(mode="json")],
                        "max_attempts_per_provider": 1,
                    },
                }],
            })
            for case in request.cases:
                remaining_cost = request.max_total_estimated_cost_usd - spent
                remaining_seconds = int(request.max_total_seconds - (monotonic() - started))
                if remaining_cost <= 0 or remaining_seconds < 1:
                    break
                if candidate.estimated_cost_usd > remaining_cost or candidate.estimated_latency_seconds >= remaining_seconds:
                    break
                policy = RoutingPolicy(
                    allowed_providers=[candidate.provider],
                    max_estimated_cost_usd=remaining_cost,
                    max_latency_seconds=remaining_seconds,
                    allow_provider_fallback=False,
                )
                outcome = await self._executor.execute(
                    user_id=user_id, workflow=workflow, routing_policy=policy, input_text=case.input_text,
                )
                spent += outcome.usage.estimated_cost_usd
                cases.append(CaseResult(
                    case_name=case.name, run_id=outcome.run_id, status=outcome.status,
                    passed=outcome.status == RunStatus.SUCCEEDED and evaluate_output(outcome.output or "", case),
                    usage=outcome.usage,
                ))
            count = len(request.cases)
            complete = len(cases) == count
            successes = sum(case.status == RunStatus.SUCCEEDED for case in cases)
            measured = candidate.model_copy(update={
                "quality_score": sum(case.passed for case in cases) / count,
                "estimated_cost_usd": sum(case.usage.estimated_cost_usd for case in cases) / len(cases) if cases else candidate.estimated_cost_usd,
                "estimated_latency_seconds": sum(case.usage.latency_ms for case in cases) / (1000 * len(cases)) if cases else candidate.estimated_latency_seconds,
                "available": complete and successes == count,
            })
            results.append(ModelBenchmarkResult(candidate=measured, cases=cases,
                           success_rate=successes / count, complete=complete))
        complete = all(result.complete for result in results)
        recommendation = None
        if complete:
            try:
                recommendation = select_model(request.routing_policy, [result.candidate for result in results])
            except NoEligibleModelError:
                pass
        return BenchmarkResult(name=request.name, task_fingerprint=task_fingerprint(request.prompt, request.system_prompt),
                               models=results, recommendation=recommendation,
                               total_estimated_cost_usd=spent, elapsed_seconds=monotonic() - started,
                               complete=complete)


def apply_benchmark_evidence(workflow: WorkflowDefinition, report: BenchmarkResult) -> WorkflowDefinition:
    """Use server-persisted measured candidates for a matching single-agent task."""
    if not report.complete or len(workflow.nodes) != 1 or workflow.nodes[0].kind != NodeKind.AGENT:
        raise ValueError("Benchmark routing requires a complete report and a single agent node.")
    node = workflow.nodes[0]
    prompt = node.configuration.get("prompt")
    system_prompt = node.configuration.get("system_prompt", "")
    if not isinstance(prompt, str) or not isinstance(system_prompt, str):
        raise ValueError("Agent prompt configuration is invalid.")
    if task_fingerprint(prompt, system_prompt) != report.task_fingerprint:
        raise ValueError("Benchmark evidence does not match this agent's prompt configuration.")
    configuration = {**node.configuration,
                     "model_candidates": [model.candidate.model_dump(mode="json") for model in report.models]}
    return workflow.model_copy(update={"nodes": [node.model_copy(update={"configuration": configuration})]})
