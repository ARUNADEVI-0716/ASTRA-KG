"""Offline checks for demo export integrity and the upload allowlist."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pipeline.integration.demo_graph import build_demo
from pipeline.integration.graph_exporter import export
from pipeline.integration.import_demo import aura_config, verified_demo


class DemoGraphTests(TestCase):
    def test_round_trip_and_reject_changed_export_with_valid_manifest(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            graph = build_demo()
            export(graph, path)
            loaded = verified_demo(path).graph
            self.assertEqual((len(loaded.nodes), len(loaded.edges)), (22, 22))
            self.assertEqual(loaded.expected_claims, {"demo-claim-a": "pending_review"})
            graph.nodes["demo-survey"]["name"] = "Modified fictional exercise"
            export(graph, path)
            with self.assertRaisesRegex(ValueError, "differs from"):
                verified_demo(path)

    def test_demo_destination_requires_verified_aura_tls(self):
        with TemporaryDirectory() as directory:
            config = Path(directory) / "fixture.env"
            for uri in ("bolt://localhost:7687", "neo4j+s://other.example.org",
                        "neo4j+ssc://fictional.databases.neo4j.io"):
                with self.subTest(uri=uri):
                    config.write_text(f"NEO4J_URI={uri}\nNEO4J_USERNAME=fixture\nNEO4J_PASSWORD=fixture\nNEO4J_DATABASE=neo4j\n",
                                      encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "secure driver URI"):
                        aura_config(config)
