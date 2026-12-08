import unittest

from pipeline.integration.graph_builder import Graph
from pipeline.integration.graph_validator import validate


class GraphValidatorTests(unittest.TestCase):
    def setUp(self):
        self.graph = Graph()
        for key, label in (("a", "Mission"), ("b", "Mission"), ("v", "LaunchVehicle")):
            self.graph.node(key, label, key, "source_attributed")

    def test_duplicate_edges_are_coalesced(self):
        for note in ("First", "Second", "First"):
            self.graph.edge("a", "LAUNCHED_BY", "v", "source_supported", "factual", "fixture", note)
        self.assertEqual(len(self.graph.edges), 1)
        self.assertEqual(len(next(iter(self.graph.edges.values()))["decision_rationale"]), 2)
        self.assertFalse(validate(self.graph)["errors"])

    def test_endpoints_schema_and_provenance(self):
        for source, kind, target in (("a", "LAUNCHED_BY", "absent"), ("v", "LAUNCHED_BY", "a"),
                                     ("a", "INVENTED", "b"), ("a", "FOLLOWS_ON_FROM", "a")):
            self.graph.edge(source, kind, target, "source_supported", "factual", "fixture", "Example",
                            evidence=["missing-span"], records=["missing-doc"])
        errors = validate(self.graph)["errors"]
        self.assertTrue(any("endpoint or prohibited self-loop" in item for item in errors))
        self.assertTrue(any("direction or partition" in item for item in errors))
        self.assertTrue(any("Unknown edge evidence" in item for item in errors))
        self.assertTrue(any("Unknown edge source" in item for item in errors))

    def test_prohibited_cycle(self):
        for source, target in (("a", "b"), ("b", "a")):
            self.graph.edge(source, "FOLLOWS_ON_FROM", target, "source_supported", "factual", "fixture", "Example")
        self.assertIn("Prohibited cycle: FOLLOWS_ON_FROM", validate(self.graph)["errors"])

    def test_claim_promotion_and_lost_conflict(self):
        self.graph.node("c", "EngineeringClaim", "Fictional claim", "verified")
        self.graph.expected_claims["c"] = "pending_review"
        self.graph.expected_conflicts.add("lost")
        self.graph.edge("c", "MENTIONS_ENTITY", "a", "confirmed", "factual", "fixture", "Example")
        errors = validate(self.graph)["errors"]
        self.assertIn("Claim ID or verification status preservation failed", errors)
        self.assertIn("Conflict ID preservation failed", errors)
        self.assertTrue(any("leaked" in item for item in errors))
