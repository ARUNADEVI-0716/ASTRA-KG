from copy import deepcopy
from unittest import TestCase

from pipeline.integration.graph_builder import Graph, add_claim, document
from pipeline.intelligence.failure_enrichment import apply_review


class FailureEnrichmentTests(TestCase):
    def setUp(self):
        self.graph = Graph()
        document(self.graph, "fiction:source", "technical_report", "Fixture report", "https://example.org")
        add_claim(self.graph, "fiction:claim", "fiction:source", "candidate_unverified", "Fixture observation",
                  {"start": 0, "end": 19, "page_number": 1}, valid=True)
        self.graph.node("mission", "Mission", "Fixture mission", "source_attributed")
        self.graph.node("failure", "FailureEvent", "Fixture event", "source_attributed")
        self.plan = {"review_id": "fixture", "decisions": [
            {"candidate_id": "fiction:claim", "current_status": "candidate_unverified",
             "source_id": "fiction:source", "exact_evidence": "Fixture observation",
             "locator": [0, 19, None, 1], "decision": "approve_scoped_assertion"}],
            "entities": [], "relationships": [
                {"source": "mission", "kind": "EXPERIENCED_FAILURE", "target": "failure",
                 "candidate_ids": ["fiction:claim"], "rationale": "Observed fixture event."}]}

    def test_approved_scope_reuses_span_and_preserves_claim(self):
        claim = deepcopy(self.graph.nodes["fiction:claim"])
        original_span = claim["properties"]["evidence_span_id"]
        apply_review(self.graph, self.plan)
        factual, = [edge for edge in self.graph.edges.values() if edge["relationship_type"] == "EXPERIENCED_FAILURE"]
        self.assertEqual(factual["evidence_ids"], [original_span])
        self.assertEqual(self.graph.nodes["fiction:claim"], claim)
        self.assertEqual(self.graph.nodes["failure"]["provenance_reference"][0]["evidence_span_id"], original_span)

    def test_drift_or_pending_decision_prevents_factual_link(self):
        for field, value in (("exact_evidence", "drift"), ("decision", "keep_pending")):
            plan = deepcopy(self.plan)
            plan["decisions"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                apply_review(self.graph, plan)
            self.assertFalse(any(edge["relationship_type"] == "EXPERIENCED_FAILURE"
                                 for edge in self.graph.edges.values()))
