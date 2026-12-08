from pathlib import Path
from unittest import TestCase

from knowledge_graph.query_policy import TRUSTED_PATH_PREDICATE


class QueryPolicyTests(TestCase):
    def test_factual_path_excludes_claims_and_review_edges(self):
        self.assertIn("all(r IN relationships(p) WHERE r.partition = 'factual')", TRUSTED_PATH_PREDICATE)
        self.assertIn("NOT n:EngineeringClaim", TRUSTED_PATH_PREDICATE)
        text = (Path(__file__).resolve().parents[1]/"knowledge_graph/queries/browser_examples.cypher").read_text(
            encoding="utf-8-sig")
        blocks = [block for block in text.split(";") if block.strip()]
        self.assertEqual(len(blocks), 5)
        self.assertTrue(all("r.partition = 'factual'" in block for block in blocks[:3]))
        self.assertIn("r.partition = 'derived'", blocks[3])
        self.assertIn("claim.partition = 'candidate'", blocks[4])
