"""Synthetic contract and trust checks for integrated mission intelligence."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from knowledge_graph.evidence import Citation
from knowledge_graph.query_models import GraphEdge, GraphNode, QueryMetadata, QueryResponse
from pipeline.intelligence.failure_patterns import FailureCase
from pipeline.intelligence.mission_dates import compare_dates, date_interval
from pipeline.intelligence.mission_intelligence import MissionIntelligence


def result(data, status="ok", truncated=False):
    return QueryResponse(status, data, QueryMetadata(0, truncated=truncated))


def node(key, label, status="source_attributed"):
    return GraphNode(key, key if label == "Mission" else None, key, label, status,
                     ("fixture-doc",), (), None, None)


def edge(kind, source, target, partition="factual"):
    return GraphEdge(f"{kind}:{source}:{target}", source, target, kind, partition, "source_attributed",
                     ("fixture-doc",), ())


def observation(key, values, raw=None):
    return {"observation_id": key, "source_record_id": key, "url": f"https://example.org/{key}",
            "source_date_text": raw, "values": values}


def related(item, link):
    return {"entity": item, "relationship": link}


def profile(subject, observations=(), links=()):
    return result({"entity": subject, "source_observations": observations, "related": links})


class MissionIntelligenceTests(TestCase):
    def setUp(self):
        self.queries = Mock()
        self.service = MissionIntelligence(self.queries)
        self.service.failures = Mock()
        self.alpha, self.beta = node("fixture-alpha", "Mission"), node("fixture-beta", "Mission")
        self.subsystem = node("fixture-guidance", "Subsystem")
        self.lesson = node("fixture-lesson", "EngineeringLesson", "derived; review required")
        self.task = node("Review fixture guidance procedure", "VerificationActivity", "derived; review required")
        self.event = node("fixture-event", "FailureEvent")
        self.lesson_edge = edge("HAS_LESSON", self.event.node_id, self.lesson.node_id, "derived")
        self.effect = edge("AFFECTS_SUBSYSTEM", self.event.node_id, self.subsystem.node_id)
        self.case = FailureCase(self.alpha, self.event, edge("EXPERIENCED_FAILURE", self.alpha.node_id,
                                self.event.node_id), (self.subsystem,), (), ({"lesson": self.lesson,
                                "relationship": self.lesson_edge, "classification": "derived_lesson"},),
                                None, (), "indirect_provenance", (), (self.effect,))
        self.service.failures.cases.return_value = result({}), [self.case]
        self.citation = Citation(**{name: ("https://example.org/doc" if name == "url" else
                                           ("page_number", "excerpt") if name == "unavailable_fields" else None)
                                    for name in Citation.__dataclass_fields__})
        self.queries.evidence.return_value = result({"target": self.event, "citations": [self.citation],
            "coverage": {"classification": "indirect_provenance"}, "missing_references": []})
        self.queries.conflicts.return_value = result({"unresolved_findings": []})
        self.queries.profile.return_value = profile(self.alpha)

    def test_advisor_explains_selection_and_ignores_unrelated_cases(self):
        unrelated = replace(self.case, mission=self.beta, failure=node("unrelated", "FailureEvent"),
                            subsystems=(), support_edges=(), lessons=())
        self.service.failures.cases.return_value = result({}), [self.case, unrelated]
        self.queries.profile.side_effect = [profile(self.alpha), profile(self.beta)]
        response = self.service.advise(self.alpha.node_id)
        self.assertEqual(response.status, "ok")
        item, = response.data["items"]
        self.assertEqual(item["relevance_score"], 75)
        self.assertEqual({signal["reason"] for signal in item["reasons"]},
                         {"documented_mission_history", "documented_subsystem_context"})
        self.assertEqual(item["classification"], "derived_advice")

    def test_checklist_keeps_draft_status_and_requires_attributed_derived_edges(self):
        task_edge = edge("REQUIRES_VERIFICATION", self.lesson.node_id, self.task.node_id, "derived")
        row = {"lesson_id": self.lesson.node_id, "task": self.task, "relationship": task_edge}
        self.queries.verification_tasks.return_value = result({"derived_opt_in": [
            row, {**row, "relationship": replace(task_edge, partition="candidate")},
            {**row, "relationship": replace(task_edge, source_record_ids=())}]})
        item, = self.service.checklist(self.alpha.node_id).data["items"]
        self.assertEqual(item["citations"], [self.citation])
        self.assertEqual(item["action"], self.task.name)
        self.assertIsNone(item["acceptance_criteria"])
        self.assertTrue(item["review_required"])

    def test_temporal_distinguishes_precision_scope_and_contradiction(self):
        self.queries.profile.return_value = profile(self.alpha, [
            observation("year", {"launch_date": ["2023"]}),
            observation("day", {"launch_date": ["2023-01-03"]}),
            observation("other-day", {"launch_date": ["2023-01-09"]}),
            observation("plan", {"planned_launch_date": ["2022-06-01"]}),
            observation("ambiguous", {"launch_date": ["2023-09-01"]}, "01/09/2023")])
        items = self.service.temporal(self.alpha.node_id).data["items"]
        kinds = {item["classification"] for item in items}
        self.assertEqual(kinds, {"compatible_precision", "contradictory_observations",
                                 "different_event_scope", "ambiguous_date_format"})
        self.assertTrue(all(len(item["citations"]) == 2 for item in items))

    def test_temporal_separates_same_source_discrepancy_and_unresolved_identity(self):
        one = {"value": "2024-09-30", "url": "https://example.org/1", "source_record_id": "1"}
        two = {**one, "value": "2024-10-01"}
        self.assertEqual(compare_dates("launch_date", one, two), "within_source_discrepancy")
        two.update(url="https://example.org/2", source_record_id="2")
        self.assertEqual(compare_dates("launch_date", one, two, identity_uncertain=True), "scope_requires_review")
        self.assertIsNone(date_interval("2024-02-30"))

    def test_technology_links_and_chronology_are_separate(self):
        vehicle = node("fixture-launcher", "LaunchVehicle")
        candidate = node("candidate-launcher", "LaunchVehicle")
        self.queries.profile.side_effect = [
            profile(self.alpha, [observation("a", {"launch_date": ["2010"]})],
                    [related(vehicle, edge("LAUNCHED_BY", self.alpha.node_id, vehicle.node_id)),
                     related(candidate, edge("LAUNCHED_BY", self.alpha.node_id, candidate.node_id, "candidate"))]),
            profile(self.beta, [observation("b", {"launch_date": ["2012-03"]})],
                    [related(vehicle, edge("LAUNCHED_BY", self.beta.node_id, vehicle.node_id))])]
        item, = self.service.technology([self.alpha.node_id, self.beta.node_id]).data["items"]
        self.assertEqual(item["technology_id"], vehicle.node_id)
        self.assertEqual(item["earlier_launch_pairs"], [(self.alpha.node_id, self.beta.node_id)])

    def test_impact_separates_hypothesis_from_documented_trace(self):
        item, = self.service.impact(self.subsystem.name, scenario="unavailability").data["items"]
        self.assertEqual(item["classification"], "hypothetical_impact")
        self.assertFalse(item["propagation_established"])
        self.assertEqual(item["documented_trace"]["relationships"], [self.case.relationship, self.effect])
        self.assertEqual(self.service.impact("unknown subsystem").status, "insufficient_evidence")

    def test_uncertainty_preserves_pending_claim_and_missing_field_status(self):
        claim = node("fixture-claim", "EngineeringClaim", "pending_review")
        self.queries.evidence.return_value = result({"target": claim, "citations": [self.citation],
            "coverage": {"classification": "direct_evidence"}, "missing_references": [{"reference_id": "unknown"}]})
        self.queries.conflicts.return_value = result({"unresolved_findings": [{"finding_id": "fixture"}]})
        item, = self.service.uncertainty(claim.node_id, kind="claim").data["items"]
        self.assertEqual((item["knowledge_partition"], item["verification_status"]),
                         ("review_audit", "pending_review"))
        self.assertIn("page_number", item["unavailable_citation_fields"])
        self.assertTrue(item["unresolved_findings"] and item["missing_references"])

    def test_ambiguity_and_truncation_propagate(self):
        self.queries.profile.return_value = result({"matches": ["fixture-a", "fixture-b"]}, "ambiguous")
        self.assertEqual(self.service.advise("fixture").status, "ambiguous")
        self.service.failures.cases.return_value = result({}, truncated=True), []
        self.assertEqual(self.service.impact(self.subsystem.name).status, "incomplete")

    def test_existing_ambiguous_format_finding_applies_to_matching_pair_only(self):
        self.queries.profile.return_value = profile(self.alpha, [
            observation("first", {"launch_date": ["2024-04-05"]}),
            observation("second", {"launch_date": ["2024-05-04"]})])
        self.queries.conflicts.return_value = result({"unresolved_findings": [{
            "field": "launch_date", "category": "ambiguous_format", "finding_id": "fixture-finding",
            "sides": [{"stored_reference": {"observation_id": "first", "value": "2024-04-05"}},
                      {"stored_reference": {"observation_id": "second", "value": "2024-05-04"}}],
        }]})
        item, = self.service.temporal(self.alpha.node_id).data["items"]
        self.assertEqual(item["classification"], "ambiguous_date_format")
        self.assertEqual(item["stored_finding_id"], "fixture-finding")
