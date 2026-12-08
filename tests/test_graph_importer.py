from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from knowledge_graph.connection import DatabaseError
from knowledge_graph.graph_importer import edge_query, import_graph, node_query, write_batch
from pipeline.integration.graph_schema import load_schema
from test_import_validator import example


class GraphImporterTests(TestCase):
    def test_queries_allowlist_and_parameters(self):
        schema = load_schema()
        self.assertIn("UNWIND $rows", node_query("Mission", schema))
        self.assertIn("ON CREATE SET", edge_query("PART_OF", schema))
        with self.assertRaises(ValueError):
            node_query("Mission\x60 DELETE n", schema)
        with self.assertRaises(ValueError):
            edge_query("UNKNOWN", schema)

    def test_batch_mismatch_raises_for_rollback(self):
        tx = MagicMock()
        tx.run.return_value.single.return_value = {"processed": 0}
        with self.assertRaisesRegex(DatabaseError, "rolled back"):
            write_batch(tx, "UNWIND $rows", [{"node_id": "fixture"}], True)
        tx.run.assert_called_once_with("UNWIND $rows", rows=[{"node_id": "fixture"}])

    def test_repeat_and_partition_verification(self):
        with TemporaryDirectory() as folder:
            snapshot = example(Path(folder))
        nodes, edges = {}, {}
        connection = MagicMock()

        def read(callback):
            if callback.__name__ == "inventory":
                return {}
            return list(nodes.values()), list(edges.values())

        def write(callback, statement, batch, is_node):
            self.assertLessEqual(len(batch), 2)
            count = 0
            for row in batch:
                if is_node and row["node_id"] not in nodes:
                    nodes[row["node_id"]] = dict(labels=["AstraKG", row["node_label"]], props=row)
                    count += 1
                if not is_node and row["edge_id"] not in edges:
                    edges[row["edge_id"]] = dict(kind=row["relationship_type"], source=row["source_node_id"],
                                                 target=row["target_node_id"], props=row)
                    count += 1
            return count

        connection.execute_read.side_effect = read
        connection.execute_write.side_effect = write
        with patch("knowledge_graph.graph_importer.initialize", return_value={}):
            first, second = {}, {}
            self.assertEqual(import_graph(connection, snapshot, 2, first),
                             import_graph(connection, snapshot, 2, second))
        self.assertEqual(list(first["stages"]), ["nodes", "factual", "derived", "candidate"])
        self.assertTrue(all(result["verified"] for result in first["stages"].values()))
        self.assertEqual(sum(stage["created"] for stage in second["stages"].values()), 0)
        self.assertEqual(sum(stage["matched"] for stage in second["stages"].values()), len(nodes)+len(edges))

    def test_unexpected_content_blocks_writes(self):
        with TemporaryDirectory() as folder:
            snapshot = example(Path(folder))
        conn = MagicMock()
        conn.execute_read.return_value = ([{"labels":["Other"],"props":{"node_id":"other"}}], [])
        with self.assertRaisesRegex(ValueError, "stopped"):
            import_graph(conn, snapshot, 10, {})
        conn.execute_write.assert_not_called()
