import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet

from repositories.executions import SupabaseExecutionRepository
from security import decrypt_api_key


class ExecutionRepositoryTests(unittest.TestCase):
    def test_checkpoint_is_encrypted_and_claim_matches_owner_status_and_node(self):
        client = MagicMock()
        query = client.table.return_value
        query.update.return_value = query
        query.eq.return_value = query
        repository = SupabaseExecutionRepository(client)
        with patch.dict(os.environ, {"ENCRYPTION_KEY": Fernet.generate_key().decode()}):
            query.execute.return_value = SimpleNamespace(data=[{"id": "run"}])
            repository.pause_run("run", "node", "sensitive continuation")
            values = query.update.call_args.args[0]
            self.assertNotIn("sensitive continuation", values["encrypted_checkpoint"])
            self.assertEqual(decrypt_api_key(values["encrypted_checkpoint"]), "sensitive continuation")
            query.eq.reset_mock()
            query.execute.return_value = SimpleNamespace(data=[values])
            claimed = repository.claim_waiting_run(run_id="run", user_id="owner", node_id="node")
            self.assertEqual(claimed, "sensitive continuation")
            self.assertEqual([call.args for call in query.eq.call_args_list], [
                ("id", "run"), ("user_id", "owner"), ("status", "waiting_approval"), ("pending_node_id", "node"),
            ])
            query.execute.return_value = SimpleNamespace(data=[])
            self.assertIsNone(repository.claim_waiting_run(run_id="run", user_id="other", node_id="node"))
