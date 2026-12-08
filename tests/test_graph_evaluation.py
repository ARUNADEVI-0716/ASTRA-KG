from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from knowledge_graph.evaluation_benchmark import benchmark, evaluate, execute_case, load_cases, performance
from knowledge_graph.graph_evaluation import citation_audit, content_digest, quality, quantity, schema_digest
from knowledge_graph.query_models import QueryMetadata, QueryResponse
from pipeline.integration.graph_builder import build
from test_graph_builder import fixture


class SyntheticService:
    def __init__(self):
        self.timing = 0

    def search(self, term):
        self.timing += 1
        result = {
            "Fictional orbiter": ("ok", [{"name": term}]),
            "Missing fixture": ("not_found", []),
            "Fictional twin": ("ambiguous", [{"name": term}, {"name": term}]),
        }
        status, rows = result[term]
        return QueryResponse(status, {"matches": rows}, QueryMetadata(self.timing))


class EvaluationTests(TestCase):
    def test_reference_cases_repeat_without_timings(self):
        cases = load_cases(Path(__file__).with_name("fixtures") / "m4_benchmark_synthetic.json")
        service = SyntheticService()
        first, second = benchmark(service, cases), benchmark(service, cases)
        self.assertEqual(first, second)
        self.assertTrue(all(item["passed"] for item in first))
        timing = performance(service, cases, 2)
        self.assertEqual(timing["cases"]["fixture-match"]["samples_ms"], [8, 9])

    def test_failed_case_preserves_expected_and_actual(self):
        case = {"id": "different", "category": "search", "operation": "search", "args": ["Missing fixture"],
                "expect": [{"path": "status", "op": "eq", "value": "ok"}]}
        result = execute_case(SyntheticService(), case)
        check = result["checks"][0]
        self.assertFalse(result["passed"])
        self.assertEqual(check["expected"]["value"], "ok")
        self.assertEqual(check["actual"], "not_found")
        self.assertTrue(check["explanation"])
        self.assertEqual(evaluate({"x": []}, {"path": "x.*.status", "op": "all_eq", "value": "verified"}),
                         (False, {"missing_field": True}))

    def test_quality_denominators_and_span_offsets(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            fixture(root)
            graph = build(root, root)
            audit = citation_audit(graph, root)
            metrics = quality(graph)
        self.assertEqual(audit["offset_statuses"], {"matched": 1})
        self.assertEqual(audit["document_citations_resolved"], quantity(1, 1))
        self.assertEqual(metrics["mission_missing_observations"]["launch_date"], quantity(0, 2))
        self.assertEqual(sum(row["count"] for row in metrics["edge_evidence_coverage"].values()), len(graph.edges))
        self.assertIsNone(quantity(0, 0)["percentage"])

    def test_fingerprints_ignore_only_row_order(self):
        a, b = {"row": 1}, {"row": 2}
        self.assertEqual(content_digest(([a, b], [])), content_digest(([b, a], [])))
        self.assertNotEqual(content_digest(([a, b], [])), content_digest(([a], [b])))
        index = {"name": "index", "state": "ONLINE"}
        self.assertNotEqual(schema_digest({"indexes": [index]}),
                            schema_digest({"indexes": [dict(index, state="POPULATING")]}))
