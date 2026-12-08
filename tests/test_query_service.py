from dataclasses import asdict
import json
from unittest import TestCase
from unittest.mock import MagicMock, patch

from knowledge_graph import entity_queries as cypher, query_cli
from knowledge_graph.connection import DatabaseError
from knowledge_graph.query_service import QueryService


def node(id, name, label="Mission", aliases=()):
    return dict(node_id=id, canonical_entity_id=id, name=name, node_label=label,
                verification_status="source_attributed", source_ids=["fixture:source"],
                properties=json.dumps({"aliases": aliases}))


def edge(id, source, target, label="PART_OF", partition="factual"):
    return dict(edge_id=id, source_node_id=source, target_node_id=target,
                relationship_type=label, partition=partition, verification_status="source_supported")


class Result:
    def __init__(self, rows):
        self.rows = rows

    def data(self):
        return self.rows

    def single(self):
        return self.rows[0]


class Fixture:
    def __init__(self):
        self.a = node("astra-a", "Example Orbiter", aliases=["Fixture Survey"])
        self.b = node("astra-b", "Example Orbiter 2")
        self.c = node("astra-c", "Example Probe")
        self.d = node("astra-d", "Example Probe")
        self.subsystem = node("s", "Fixture Navigation", "Subsystem")
        self.failure = node("f", "Fictional failure", "FailureEvent")
        self.lesson = node("l", "Fictional lesson", "EngineeringLesson")
        self.calls = []

    def run(self, query, **params):
        self.calls.append((query, params))
        catalog = [self.b, self.a, self.c, self.d]
        if query == cypher.BY_ID:
            rows = [r for r in catalog if r["node_id"] == params["term"]]
        elif query == cypher.BY_NAME:
            term, mode = params["term"], params["mode"]
            if mode == "exact":
                rows = [r for r in catalog if term == r["name"]]
            elif mode == "insensitive":
                rows = [r for r in catalog if term.lower() == r["name"].lower()]
            else:
                rows = [r for r in catalog if term.lower() in r["name"].lower()]
        elif query == cypher.WITH_ALIASES:
            rows = [self.a]
        elif query == cypher.CONFLICT_COUNT:
            return Result([{"count": int("astra-a" in params["marker"])}])
        elif query == cypher.OBSERVATIONS:
            return Result([{"id": "obs", "payload": json.dumps({"observation": {
                "source_record_id": "fixture:source", "values": {"launch_date": ["2032"]}}})}]
                if params["id"] == "astra-a" else [])
        elif query == cypher.FAILURES:
            return Result([{"mission": self.a, "failure": self.failure,
                            "edge": edge("failure", "astra-a", "f", "EXPERIENCED_FAILURE")}]
                          if params["mission"] in (None, "astra-a") else [])
        elif query == cypher.SUBSYSTEM:
            rows = [self.subsystem] if params["term"] == self.subsystem["name"] else []
        elif query == cypher.DERIVED_LESSONS:
            return Result([{"failure": self.failure, "lesson": self.lesson,
                            "edge": edge("derived", "f", "l", "HAS_LESSON", "derived")}])
        else:
            raise AssertionError("Unexpected query")
        return Result([{"node": row} for row in rows[:params["cap"]]])


class QueryServiceTests(TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.connection = MagicMock()
        self.connection.execute_read.side_effect = self.read
        self.query = QueryService(self.connection)

    def read(self, operation):
        self.assertEqual(operation.timeout, 5)
        return operation(self.fixture)

    def test_name_search_ranking_alias_id_and_ambiguity(self):
        self.assertEqual(self.query.search("Example Orbiter").data["matches"][0].node_id, "astra-a")
        self.assertEqual(self.query.search("example orbiter", mode="exact").status, "not_found")
        self.assertEqual(self.query.search("example orbiter", mode="insensitive").status, "ok")
        self.assertEqual(self.query.search("Fixture Survey", mode="alias").data["matches"][0].node_id, "astra-a")
        self.assertEqual(self.query.search("astra-a", mode="id").status, "ok")
        self.assertEqual(self.query.profile("Example Probe").status, "ambiguous")
        self.assertEqual(self.query.search("Unsupported").status, "not_found")
        self.assertTrue(self.query.search("Example", limit=1).metadata.truncated)

    def test_user_terms_are_parameters_and_filters_are_validated(self):
        term = "fixture ' RETURN n"
        self.query.search(term)
        query, params = self.fixture.calls[0]
        self.assertNotIn(term, query)
        self.assertEqual(params["term"], term)
        with self.assertRaisesRegex(ValueError, "Depth"):
            self.query.neighbours("astra-a", depth=4)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.query.path("astra-a", "astra-b", relationship_types=["UNRECOGNIZED"])
        self.connection.execute_write.assert_not_called()

    def test_profile_missing_information_and_comparison(self):
        with patch("knowledge_graph.traversal.adjacency", return_value=({}, False)):
            result = self.query.profile("astra-a")
            comparison = self.query.compare(["astra-a", "astra-b"])
        self.assertEqual(result.data["observed_values"]["launch_date"], ["2032"])
        self.assertIsNone(result.data["observed_values"]["mission_outcome"])
        self.assertEqual(result.data["audit"]["unresolved_conflict_count"], 1)
        self.assertEqual(comparison.data["fields"]["launch_date"]["missing"], ["astra-b"])
        self.assertEqual(comparison.data["fields"]["launch_date"]["comparison"], "missing_information")
        self.assertEqual(json.loads(json.dumps(asdict(result)))["status"], "ok")

    def test_failure_history_keeps_derived_separate(self):
        with patch("knowledge_graph.traversal.adjacency", return_value=({}, False)):
            history = self.query.failures("astra-a")
            opted = self.query.failures(subsystem="Fixture Navigation", include_derived=True)
        self.assertNotIn("derived_opt_in", history.data)
        self.assertEqual(history.data["documented"][0]["relationship"].partition, "factual")
        self.assertEqual(opted.data["derived_opt_in"][0]["relationship"].partition, "derived")

    def test_timeout_cli_preserves_safe_error_category(self):
        import io
        from contextlib import redirect_stdout
        stream = io.StringIO()
        with patch.object(query_cli, "load_config"), patch.object(query_cli, "Neo4jConnection"), patch.object(
                query_cli.QueryService, "search", side_effect=DatabaseError("timeout", "Neo4j timed out.")):
            with redirect_stdout(stream):
                self.assertEqual(query_cli.main(["search", "fixture"]), 6)
        self.assertEqual(json.loads(stream.getvalue())["category"], "timeout")
