import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.integration.graph_builder import Graph
from pipeline.integration.graph_exporter import export, verify_manifest


class GraphExporterTests(unittest.TestCase):
    def test_csv_unicode_multiline_and_manifest_integrity(self):
        graph = Graph()
        name = 'Étoile, "fixture"\nline two'
        graph.node("a", "Mission", name, "source_attributed")
        with TemporaryDirectory() as temp:
            path = Path(temp)
            manifest = export(graph, path)
            self.assertEqual(verify_manifest(path), manifest)
            self.assertEqual(manifest["default_trusted_files"], ["nodes.csv", "factual_edges.csv"])
            with (path / "nodes.csv").open(encoding="utf-8", newline="") as stream:
                row, = csv.DictReader(stream)
            self.assertEqual(row["name:string"], name)
            updated = (path / "nodes.csv").read_text(encoding="utf8").replace("line two", "modified")
            (path / "nodes.csv").write_text(updated, encoding="utf8")
            with self.assertRaisesRegex(ValueError, "checksum"):
                verify_manifest(path)
