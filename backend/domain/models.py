"""Versioned domain contracts independent from HTTP, database, and AI SDKs."""

from enum import Enum
from typing import Any, Dict, List, Literal

from pydantic import BaseModel, Field, model_validator


class Provider(str, Enum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"


class NodeKind(str, Enum):
    AGENT = "agent"
    RETRIEVAL = "retrieval"
    TRANSFORM = "transform"
    HUMAN_APPROVAL = "human_approval"


class RiskLevel(str, Enum):
    LOW = "low"
    HIGH = "high"


class AgentDefinition(BaseModel):
    """A portable agent configuration, not a framework-specific runtime agent."""

    name: str = Field(min_length=1, max_length=120)
    instructions: str = Field(min_length=1, max_length=20_000)
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    temperature: float = Field(default=0.2, ge=0, le=2)


class WorkflowNode(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    kind: NodeKind
    label: str = Field(min_length=1, max_length=120)
    risk_level: RiskLevel = RiskLevel.LOW
    configuration: Dict[str, Any] = Field(default_factory=dict)


class WorkflowEdge(BaseModel):
    source: str
    target: str


class WorkflowDefinition(BaseModel):
    """A versionable directed acyclic workflow graph."""

    name: str = Field(min_length=1, max_length=120)
    nodes: List[WorkflowNode] = Field(min_length=1, max_length=100)
    edges: List[WorkflowEdge] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_references_and_uniqueness(self) -> "WorkflowDefinition":
        node_ids = [node.id for node in self.nodes]
        if len(node_ids) != len(set(node_ids)):
            raise ValueError("Workflow node IDs must be unique.")

        known_nodes = set(node_ids)
        if len({(edge.source, edge.target) for edge in self.edges}) != len(self.edges):
            raise ValueError("Workflow edges must be unique.")
        for edge in self.edges:
            if edge.source not in known_nodes or edge.target not in known_nodes:
                raise ValueError("Every workflow edge must reference existing nodes.")
            if edge.source == edge.target:
                raise ValueError("A workflow node cannot depend on itself.")
        return self


class RoutingPolicy(BaseModel):
    """Explicit, explainable limits used by the future optimizer."""

    allowed_providers: List[Provider] = Field(min_length=1)
    max_estimated_cost_usd: float = Field(default=1.0, gt=0, le=100)
    max_latency_seconds: int = Field(default=120, ge=1, le=900)
    allow_provider_fallback: bool = True
    min_quality_score: float = Field(default=0, ge=0, le=1)
    objective: Literal["quality", "cost", "latency"] = "quality"
