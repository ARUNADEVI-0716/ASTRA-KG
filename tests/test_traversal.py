from unittest import TestCase
from unittest.mock import patch

from knowledge_graph import traversal
from knowledge_graph.entity_queries import ADJACENCY
from knowledge_graph.query_models import GraphEdge, GraphNode
from test_query_service import Result, edge, node


class TraversalTests(TestCase):
    def setUp(self):
        self.nodes = {key: GraphNode.from_props(node(key, key)) for key in "abcd"}
        self.edges = [GraphEdge.from_props(edge(*record)) for record in
                      [("ab","a","b"),("bc","b","c"),("ac","a","c"),("ca","c","a")]]

    def adjacent(self, tx, frontier, direction, types, labels=()):
        groups = {}
        for key in frontier:
            groups[key] = [(self.nodes[e.target_node_id], e) for e in self.edges if e.source_node_id == key]
        return groups, False

    def test_shortest_first_and_cycles_terminate(self):
        with patch.object(traversal, "adjacency", side_effect=self.adjacent):
            found, clipped = traversal.paths(None, self.nodes["a"], self.nodes["c"], 3, 3, "outgoing", ())
            missing, limited = traversal.paths(None, self.nodes["a"], self.nodes["d"], 3, 3, "outgoing", ())
            neighborhood, truncated = traversal.neighbours(None, self.nodes["a"], 3, 2, "outgoing", (), ())
        self.assertEqual([p.length for p in found["paths"]], [1, 2])
        self.assertTrue(found["shortest_guaranteed"])
        self.assertFalse(clipped or limited)
        self.assertEqual(missing["paths"], [])
        self.assertTrue(truncated)
        self.assertEqual(len(neighborhood["edges"]), 2)

    def test_exhausted_budget_is_not_a_definitive_no_path(self):
        with patch.object(traversal, "adjacency", return_value=({}, True)):
            data, truncated = traversal.paths(None, self.nodes["a"], self.nodes["d"], 3, 3, "outgoing", ())
        self.assertEqual(data["paths"], [])
        self.assertTrue(truncated)

    def test_arrow_directions_and_factual_policy(self):
        for direction, pattern in (("outgoing", "-[r]->"), ("incoming", "<-[r]-"), ("both", "-[r]-")):
            self.assertIn(pattern, ADJACENCY[direction])
            self.assertIn("r.partition = 'factual'", ADJACENCY[direction])
            self.assertIn("NOT a:EngineeringClaim", ADJACENCY[direction])
            self.assertIn("NOT b:EngineeringClaim", ADJACENCY[direction])

    def test_rejects_untrusted_or_wrong_direction_rows(self):
        class Tx:
            def __init__(self, props, label):
                self.props = props
                self.label = label

            def run(self, query, **params):
                return Result([{"id":"b", "node":node("a","a",self.label), "edge":self.props}])
        legit = edge("ab","a","b")
        self.assertEqual(traversal.adjacency(Tx(legit,"Mission"), ["b"], "incoming")[0]["b"][0][0].node_id, "a")
        for props, label, direction in ((legit,"Mission","outgoing"), (legit,"EngineeringClaim","incoming"),
                                       (dict(legit,partition="candidate"),"Mission","incoming"),
                                       (dict(legit,partition="derived"),"Mission","incoming")):
            with self.assertRaises(RuntimeError):
                traversal.adjacency(Tx(props,label), ["b"], direction)
