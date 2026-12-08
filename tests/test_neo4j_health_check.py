from contextlib import redirect_stdout
from io import StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from knowledge_graph import health_check, smoke_test
from knowledge_graph.config import Neo4jConfig
from knowledge_graph.connection import DatabaseError


class HealthTests(unittest.TestCase):
    def test_health_read_executes_parameterized_query(self):
        connection = MagicMock(config=Neo4jConfig("bolt://localhost", "neo4j", "fake-secret", "neo4j"))
        tx = MagicMock()
        result = tx.run.return_value
        result.single.return_value = {"health_check": 1}
        result.consume.return_value = SimpleNamespace(server=SimpleNamespace(agent="Neo4j/5.26.34"), database="neo4j")
        connection.execute_read.side_effect = lambda callback: callback(tx)
        health = health_check.check_connection(connection)
        self.assertEqual(health["server_version"], "5.26.34")
        self.assertEqual(health["database"], "neo4j")
        self.assertGreaterEqual(health["connectivity_latency_ms"], 0)
        connection.verify_connectivity.assert_called_once()
        tx.run.assert_called_once_with("RETURN $expected AS health_check", expected=1)

    def test_cli_exit_codes_and_missing_config(self):
        text = StringIO()
        with patch.dict("os.environ", clear=True), redirect_stdout(text):
            self.assertEqual(health_check.main(["--env-file", "absent.env"]), 2)
        self.assertEqual(json.loads(text.getvalue())["health_check"]["category"], "configuration")
        for category, code in health_check.EXIT_CODES.items():
            with self.subTest(category=category), patch.object(health_check, "load_config"), patch.object(
                    health_check, "Neo4jConnection", side_effect=DatabaseError(category, "safe message")), redirect_stdout(StringIO()):
                self.assertEqual(health_check.main([]), code)
        with patch.object(health_check, "load_config"), patch.object(health_check, "Neo4jConnection"), patch.object(
                health_check, "check_connection", return_value={"status": "passed"}), redirect_stdout(StringIO()):
            self.assertEqual(health_check.main([]), 0)

    def test_smoke_requires_opt_in(self):
        text = StringIO()
        with patch.object(smoke_test, "load_config") as config, redirect_stdout(text):
            self.assertEqual(smoke_test.main([]), 0)
        config.assert_not_called()
        self.assertEqual(json.loads(text.getvalue())["smoke_test"]["status"], "not_run")

    def test_smoke_is_parameterized_and_scoped(self):
        tx = MagicMock()
        tx.run.return_value.single.side_effect = [{"a_id": "a", "b_id": "b"},
            {"left": "left", "right": "right"}, {"removed": 1}, {"remaining": 0}]
        smoke_test.exercise(tx, "fixture-run-id")
        self.assertEqual(tx.run.call_count, 4)
        for call in tx.run.call_args_list[1:]:
            self.assertEqual(call.kwargs, {"run_id": "fixture-run-id", "a_id": "a", "b_id": "b"})
        self.assertIn("r.run_id = $run_id", tx.run.call_args_list[2].args[0])

    def test_smoke_cleanup_failure_propagates_for_rollback(self):
        tx = MagicMock()
        tx.run.return_value.single.side_effect = [{"a_id": "a", "b_id": "b"},
            {"left": "left", "right": "right"}, {"removed": 0}, {"remaining": 1}]
        with self.assertRaisesRegex(DatabaseError, "cleanup"):
            smoke_test.exercise(tx, "fixture-run-id")
