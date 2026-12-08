from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from knowledge_graph.import_validator import compare, load_snapshot
from pipeline.integration.graph_builder import build
from pipeline.integration.graph_exporter import export
from test_graph_builder import fixture


def example(root):
    fixture(root)
    graph = build(root, root)
    export(graph, root / "graph")
    return load_snapshot(root / "graph")


def database(snapshot):
    return (
        [dict(labels=["AstraKG", row["node_label"]], props=snapshot.stored(row))
         for row in snapshot.graph.nodes.values()],
        [dict(kind=row["relationship_type"], source=row["source_node_id"], target=row["target_node_id"],
              props=snapshot.stored(row)) for row in snapshot.graph.edges.values()],
    )


class ImportValidatorTests(TestCase):
    def test_manifest_and_property_conversion(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            snapshot = example(root)
            nodes, edges = database(snapshot)
            self.assertEqual(compare(snapshot, (nodes, edges))["status"], "passed")
            self.assertTrue(all(isinstance(row["props"]["source_ids"], list) for row in nodes))
            self.assertTrue(all(isinstance(row["props"]["properties"], str) for row in nodes))
            self.assertEqual(compare(snapshot, (nodes, edges))["claim_statuses"], {"candidate_unverified": 1})
            with (root / "graph/nodes.csv").open("ab") as stream:
                stream.write(b"\n")
            with self.assertRaises(ValueError):
                load_snapshot(root / "graph")

    def test_missing_duplicate_wrong_direction_and_type(self):
        with TemporaryDirectory() as folder:
            snapshot = example(Path(folder))
        nodes, edges = database(snapshot)
        edges[0]["source"], edges[0]["target"] = edges[0]["target"], edges[0]["source"]
        nodes[0]["props"]["source_ids"] = "invalid property type"
        missing = nodes.pop()["props"]["node_id"]
        nodes.append(nodes[0])
        verification = compare(snapshot, (nodes, edges))
        self.assertEqual(verification["status"], "failed")
        self.assertIn(missing, verification["findings"]["nodes"]["missing"])
        self.assertTrue(verification["findings"]["nodes"]["duplicates"])
        self.assertTrue(verification["findings"]["relationships"]["mismatched"])
        self.assertEqual(compare(snapshot, ([], []), required=())["status"], "passed")

    def test_unknown_type_endpoint_and_label_are_rejected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root)
            for field, value in (
                ("node_label", "FakeLabel"), ("relationship_type", "FAKE_TYPE"), ("target_node_id", "absent"),
            ):
                with self.subTest(field=field):
                    graph = build(root, root)
                    collection = graph.nodes if field == "node_label" else graph.edges
                    next(iter(collection.values()))[field] = value
                    export(graph, root / "graph")
                    with self.assertRaises(ValueError):
                        load_snapshot(root / "graph")
