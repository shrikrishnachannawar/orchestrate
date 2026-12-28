import unittest

from domain.models import WorkflowDefinition
from services.workflow_compiler import WorkflowCompilationError, compile_workflow


class WorkflowCompilerTests(unittest.TestCase):
    def test_compiles_a_dag_in_dependency_order(self) -> None:
        workflow = WorkflowDefinition.model_validate(
            {
                "name": "Research brief",
                "nodes": [
                    {"id": "research", "kind": "agent", "label": "Research"},
                    {"id": "write", "kind": "agent", "label": "Write"},
                ],
                "edges": [{"source": "research", "target": "write"}],
            }
        )
        self.assertEqual(compile_workflow(workflow).ordered_node_ids, ["research", "write"])

    def test_rejects_cycles(self) -> None:
        workflow = WorkflowDefinition.model_validate(
            {
                "name": "Cycle",
                "nodes": [
                    {"id": "one", "kind": "agent", "label": "One"},
                    {"id": "two", "kind": "agent", "label": "Two"},
                ],
                "edges": [
                    {"source": "one", "target": "two"},
                    {"source": "two", "target": "one"},
                ],
            }
        )
        with self.assertRaises(WorkflowCompilationError):
            compile_workflow(workflow)

    def test_marks_high_risk_nodes_for_approval(self) -> None:
        workflow = WorkflowDefinition.model_validate(
            {
                "name": "Code change",
                "nodes": [
                    {"id": "review", "kind": "agent", "label": "Review"},
                    {
                        "id": "execute",
                        "kind": "agent",
                        "label": "Execute",
                        "risk_level": "high",
                    },
                ],
                "edges": [{"source": "review", "target": "execute"}],
            }
        )
        self.assertEqual(compile_workflow(workflow).approval_required_node_ids, ["execute"])
