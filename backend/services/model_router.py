"""A small, explainable routing baseline.

This is intentionally rule-based. It creates reliable metrics and policy
controls before any adaptive or learning-based optimization is introduced.
"""

from domain.models import RoutingPolicy
from domain.optimization import ModelCandidate, RouteDecision


class NoEligibleModelError(ValueError):
    """Raised when no model satisfies the user's explicit routing policy."""


def select_model(
    policy: RoutingPolicy, candidates: list[ModelCandidate]
) -> RouteDecision:
    eligible, rejected = rank_eligible_models(policy, candidates)
    if not eligible:
        raise NoEligibleModelError("No model satisfies the current routing policy.")

    selected = eligible[0]
    return RouteDecision(
        selected=selected,
        rejected=rejected,
        reason=(
            f"Selected the best model for the {policy.objective} objective within "
            "the allowed provider, quality, cost, and latency limits."
        ),
    )


def rank_eligible_models(
    policy: RoutingPolicy, candidates: list[ModelCandidate]
) -> tuple[list[ModelCandidate], list[str]]:
    """Rank policy-compliant candidates for deterministic provider fallback."""
    eligible: list[ModelCandidate] = []
    rejected: list[str] = []

    for candidate in candidates:
        if not candidate.available:
            rejected.append(f"{candidate.provider.value}/{candidate.model}: unavailable")
        elif candidate.provider not in policy.allowed_providers:
            rejected.append(f"{candidate.provider.value}/{candidate.model}: provider not allowed")
        elif candidate.estimated_cost_usd > policy.max_estimated_cost_usd:
            rejected.append(f"{candidate.provider.value}/{candidate.model}: exceeds cost budget")
        elif candidate.estimated_latency_seconds > policy.max_latency_seconds:
            rejected.append(f"{candidate.provider.value}/{candidate.model}: exceeds latency budget")
        elif candidate.quality_score < policy.min_quality_score:
            rejected.append(f"{candidate.provider.value}/{candidate.model}: below quality threshold")
        else:
            eligible.append(candidate)

    def sort_key(candidate: ModelCandidate) -> tuple:
        quality, cost, latency = -candidate.quality_score, candidate.estimated_cost_usd, candidate.estimated_latency_seconds
        objectives = {
            "quality": (quality, cost, latency),
            "cost": (cost, quality, latency),
            "latency": (latency, quality, cost),
        }
        return (*objectives[policy.objective], candidate.provider.value, candidate.model)

    return sorted(
        eligible,
        key=sort_key,
    ), rejected
