from dataclasses import replace
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock

from knowledge_graph.query_models import GraphEdge, GraphNode, QueryMetadata, QueryResponse
from pipeline.intelligence.failure_patterns import FailureCase, FailurePatternService, explain_cases, rank_patterns


def node(key, label, status="source_attributed"):
    return GraphNode(key, key if label in {"Mission", "Lander"} else None, key, label, status,
                     ("fictional:source",), (), None, None)


def fixture_case(mission, event, subsystem, cause, *, label="Mission", partition="factual"):
    relation = GraphEdge(f"edge:{mission}:{event}", mission, event, "EXPERIENCED_FAILURE", partition,
                         "source_attributed", ("fictional:source",), ())
    return FailureCase(node(mission, label), node(event, "FailureEvent"), relation,
                       (node(subsystem, "Subsystem"),), (node(cause, "FailureCause"),) if cause else (),
                       (), None, (), "missing", ())


class FailurePatternTests(TestCase):
    def test_independent_synthetic_reference_scenarios(self):
        path = Path(__file__).with_name("fixtures") / "failure_patterns_synthetic.json"
        for sample in json.loads(path.read_text(encoding="utf-8-sig"))["scenarios"]:
            with self.subTest(sample=sample["id"]):
                cases = [fixture_case(*row) for row in sample["records"]]
                result = rank_patterns(cases)
                self.assertEqual(sorted(row["type"] for row in result), sample["expected"])
                self.assertEqual(rank_patterns(reversed(cases)), result)
                self.assertTrue(all(row["distinct_mission_support_count"] == 2 for row in result))

    def test_lander_is_not_relabelled_as_a_canonical_mission(self):
        a = fixture_case("mission-a", "event-a", "Navigation", "a")
        b = fixture_case("lander-b", "event-b", "Navigation", None, label="Lander")
        self.assertEqual(rank_patterns([a,b]), [])
        explanation = explain_cases([a,b])
        self.assertFalse(explanation["eligible_cross_mission_support"])
        self.assertEqual(explanation["shared_subsystems"][0].name, "Navigation")
        self.assertFalse(explanation["shared_documented_causes"])

    def test_pending_claims_and_candidate_edges_do_not_qualify(self):
        a = fixture_case("mission-a", "event-a", "Guidance", None)
        pending = fixture_case("mission-b", "event-b", "Guidance", None, partition="candidate")
        self.assertEqual(rank_patterns([a,pending]), [])
        claim = node("claim", "EngineeringClaim", "candidate_unverified")
        b = replace(fixture_case("mission-b", "event-b", "Guidance", None), causes=(claim,))
        pattern, = rank_patterns([replace(a, causes=(claim,)), b])
        self.assertEqual(pattern["type"], "shared_subsystem")
        self.assertTrue(pattern["insufficient_evidence_for_shared_cause"])

    def test_relevance_components_and_missing_evidence_are_explicit(self):
        a = fixture_case("mission-a", "event-a", "Guidance", None)
        b = replace(fixture_case("mission-b", "event-b", "Guidance", None),
                    evidence_coverage="direct_evidence", lessons=({"classification": "derived_lesson"},))
        pattern, = rank_patterns([a,b])
        self.assertEqual(pattern["evidence_coverage"], {"direct_evidence": 1, "missing": 1})
        self.assertEqual(pattern["score_components"]["evidence_availability"], 10)
        self.assertEqual(pattern["score_components"]["derived_lesson_availability"], 5)
        self.assertIn("documented_cause", a.missing_fields)
        self.assertIn("source_provenance", a.missing_fields)

    def test_query_resolution_and_unsupported_requests(self):
        queries = MagicMock()
        queries.profile.return_value = QueryResponse("ambiguous", {"matches": ["a", "b"]}, QueryMetadata(0))
        service = FailurePatternService(queries)
        self.assertEqual(service.related("Fictional twins").status, "ambiguous")
        queries.failures.assert_not_called()
        queries.failures.return_value = QueryResponse("not_found", {}, QueryMetadata(0))
        self.assertEqual(service.discover(subsystem="Missing fixture").status, "not_found")

    def test_service_labels_derived_lessons_and_checks_direction(self):
        case = fixture_case("mission-a", "event-a", "Fixture Power", None)
        queries = MagicMock()
        lesson = node("lesson", "EngineeringLesson", "derived; review required")
        edge = GraphEdge("lesson-edge", "event-a", "lesson", "HAS_LESSON", "derived", "derived", (), ())
        queries.failures.return_value = QueryResponse("ok", {"documented": [{
            "mission": case.mission,"failure": case.failure,"relationship": case.relationship,"related": []
        }], "derived_opt_in": [
            {"failure_id": "event-a", "lesson": lesson, "relationship": edge},
            {"failure_id": "event-a", "lesson": lesson, "relationship": replace(edge, partition="candidate")},
            {"failure_id": "event-a", "lesson": lesson, "relationship": replace(edge, source_node_id="other")},
        ]}, QueryMetadata(0))
        queries.profile.return_value = QueryResponse("ok", {}, QueryMetadata(0))
        queries.conflicts.return_value = QueryResponse("ok", {}, QueryMetadata(0))
        queries.evidence.return_value = QueryResponse("ok", {"coverage": {"classification": "missing"}}, QueryMetadata(0))
        service = FailurePatternService(queries)
        _, records = service.cases()
        self.assertEqual(len(records[0].lessons), 1)
        self.assertEqual(records[0].lessons[0]["classification"], "derived_lesson")
        self.assertEqual(service.discover().status, "insufficient_evidence")

    def test_component_and_mission_representations_count_once(self):
        component = replace(fixture_case("lander-a", "event-a", "guidance", None, label="Lander"),
                            associated_mission_ids=("mission-a",))
        duplicate = fixture_case("mission-a", "event-a", "guidance", None)
        other = fixture_case("mission-b", "event-b", "guidance", None)
        self.assertEqual(rank_patterns([component, duplicate]), [])
        pattern, = rank_patterns([component, duplicate, other])
        self.assertEqual(pattern["distinct_mission_support_count"], 2)
        self.assertEqual({case.failure.node_id for case in pattern["cases"]}, {"event-a", "event-b"})
        self.assertIn(component, pattern["cases"])
        self.assertEqual(rank_patterns([replace(component, associated_mission_ids=("mission-c",)),
                                        duplicate, other]), [])

    def test_profile_only_accepts_confirmed_outgoing_mission_associations(self):
        component = fixture_case("lander-a", "event-a", "guidance", None, label="Lander")
        queries = MagicMock()
        queries.failures.return_value = QueryResponse("ok", {"documented": [
            {"mission": component.mission, "failure": component.failure,
             "relationship": component.relationship, "related": []}]}, QueryMetadata(0))
        mission = node("mission-a", "Mission")
        part_of = GraphEdge("part-of", "lander-a", "mission-a", "PART_OF", "factual",
                            "confirmed", ("fictional:source",), ())
        queries.conflicts.return_value = QueryResponse("ok", {}, QueryMetadata(0))
        queries.evidence.return_value = QueryResponse("ok", {}, QueryMetadata(0))
        for link, expected in ((part_of, "mission-a"), (replace(part_of, partition="candidate"), None),
                               (replace(part_of, source_node_id="other"), None),
                               (replace(part_of, source_record_ids=()), None)):
            with self.subTest(link=link):
                queries.profile.return_value = QueryResponse("ok", {"related": [
                    {"entity": mission, "relationship": link}]}, QueryMetadata(0))
                _, (case,) = FailurePatternService(queries).cases()
                self.assertEqual(case.canonical_mission_id, expected)
