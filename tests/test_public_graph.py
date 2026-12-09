import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from knowledge_graph.import_validator import load_snapshot
from pipeline.integration.graph_builder import Graph
from pipeline.integration.graph_exporter import export
from pipeline.integration.public_graph import CHECK, FAILURE, LESSON, MISSIONS, NAV, build_public
from pipeline.integration.public_graph_sources import WIKIDATA_FIELDS, wikidata_projection


class PublicGraphTests(unittest.TestCase):
    def setUp(self):
        schema = Graph().schema
        labels = dict.fromkeys(MISSIONS, "Mission")
        labels.update({CHECK: "VerificationActivity", FAILURE: "FailureEvent",
                       LESSON: "EngineeringLesson", NAV: "Subsystem",
                       "private-claim": "EngineeringClaim", "private-excerpt": "EvidenceSpan"})
        self.original = SimpleNamespace(schema=schema, nodes={
            key: {"node_label": label, "description": "fixture private payload",
                  "verification_status": "draft"}
            for key, label in labels.items()
        })

    def test_only_reviewed_fields_survive_the_export(self):
        graph = build_public(self.original)
        with TemporaryDirectory() as directory:
            path = Path(directory)
            export(graph, path)
            verified = load_snapshot(path).graph
            published = "".join(file.read_text(encoding="utf-8") for file in path.iterdir())
        self.assertNotIn("fixture private payload", published)
        self.assertNotIn("private-claim", published)
        self.assertNotIn("private-excerpt", published)
        self.assertEqual({"factual", "derived"}, {edge["partition"] for edge in verified.edges.values()})
        self.assertEqual("draft", verified.nodes[LESSON]["verification_status"])
        for node in verified.nodes.values():
            if node["node_label"] == "SourceObservation":
                observation = node["properties"]["observation"]
                source = verified.nodes[observation["source_record_id"]]
                self.assertEqual(observation["url"], source["provenance_reference"][0]["url"])

    def test_missing_reviewed_identity_fails_closed(self):
        del self.original.nodes[FAILURE]
        with self.assertRaisesRegex(ValueError, "Reviewed identity no longer present"):
            build_public(self.original)

    def test_wikidata_projection_preserves_values_with_explicit_field_scope(self):
        row = dict.fromkeys(WIKIDATA_FIELDS, "")
        row.update(wikidata_id="Q123", wikidata_source_url="https://www.wikidata.org/wiki/Q123",
                   mission_name=json.dumps([{"value": "Fixture mission"}]),
                   mission_description="Excluded description", mission_status="Excluded status",
                   retrieval_history="Excluded local archive path",
                   launch_date=json.dumps([{"value": "2020-06-01T22:30:00Z"}]),
                   destination=json.dumps([{"value": "http://www.wikidata.org/entity/Q111"},
                                           {"value": "http://www.wikidata.org/entity/Q222"}]))
        _, _, names, fields = wikidata_projection(row)
        self.assertEqual(["Fixture mission"], names)
        self.assertEqual(["2020-06-01"], fields["launch_date"])
        self.assertEqual(["2020-06-01T22:30:00Z"], fields["launch_timestamp"])
        self.assertEqual(2, len(fields["destination"]))
        self.assertEqual({"launch_date", "launch_timestamp", "destination"}, fields.keys())
        row["wikidata_source_url"] = "https://example.org/Q123"
        with self.assertRaisesRegex(ValueError, "Unexpected Wikidata"):
            wikidata_projection(row)
