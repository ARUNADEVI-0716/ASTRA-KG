"""Offline tests of the REST adapter with injected synthetic services."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.services import Settings, load_settings
from knowledge_graph.config import ConfigError
from knowledge_graph.connection import DatabaseError
from knowledge_graph.query_models import GraphEdge, GraphNode, GraphPath, QueryMetadata, QueryResponse
from retrieval.graph_rag import AssistantAnswer
from retrieval.rag_routing import Context


BASE = "/api/v1"


def response(data, status="ok", truncated=False):
    return QueryResponse(status, data, QueryMetadata(2, truncated=truncated))


def mission(identifier):
    return GraphNode(identifier, identifier, "Fixture " + identifier, "Mission", "source_attributed",
                     ("fixture-doc",), (), None, None)


class BackendTests(TestCase):
    def setUp(self):
        self.alpha, self.beta = mission("alpha"), mission("beta")
        self.services = SimpleNamespace(queries=Mock(), intelligence=Mock(), patterns=Mock(),
                                        assistant=Mock(), ready=Mock())
        self.events = []

        @contextmanager
        def service_context(_settings):
            self.events.append("open")
            try:
                yield self.services
            finally:
                self.events.append("close")

        self.app = create_app(Settings(cors_origins=("http://localhost:5173",)),
                              service_context=service_context)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.client = self.stack.enter_context(TestClient(self.app))

    def test_search_paginates_one_ranked_window(self):
        self.services.queries.search.return_value = response(
            {"matches": [self.alpha, self.beta, mission("gamma")], "ambiguous": True}, "ambiguous")
        result = self.client.get(f"{BASE}/missions/search", params={"q": "Fixture", "offset": 1, "limit": 1})
        self.assertEqual(result.status_code, 200)
        data = result.json()["data"]
        self.assertEqual([node["node_id"] for node in data["matches"]], ["beta"])
        self.assertEqual(data["next_offset"], 2)
        self.services.queries.search.assert_called_once_with("Fixture", mode="partial", entity_type="Mission", limit=3)
        invalid = self.client.get(f"{BASE}/missions/search", params={"q": "Fixture", "offset": 99, "limit": 2})
        self.assertEqual(invalid.status_code, 400)

    def test_validation_and_resolution_errors_are_consistent(self):
        invalid = self.client.post(f"{BASE}/graph/paths", json={"start": "a", "target": "b", "depth": 4})
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "validation_error")
        self.services.queries.path.assert_not_called()
        self.services.queries.profile.return_value = response({"matches": [self.alpha,self.beta]}, "ambiguous")
        ambiguity = self.client.get(f"{BASE}/missions/twins/profile")
        self.assertEqual(ambiguity.status_code, 409)
        self.assertEqual(ambiguity.json()["error"]["details"]["matches"][0]["node_id"], "alpha")
        self.services.queries.profile.return_value = response({"matches": []}, "not_found")
        self.assertEqual(self.client.get(f"{BASE}/missions/missing/profile").status_code, 404)
        self.assertEqual(self.client.get(f"{BASE}/missing").json()["error"]["code"], "http_error")

    def test_visualization_and_path_shapes_preserve_partition(self):
        edge = GraphEdge("arc", "alpha", "beta", "PART_OF", "factual", "source_attributed", ("doc",), ())
        graph = {"nodes": [self.alpha, self.beta], "edges": [edge]}
        self.services.queries.neighbours.return_value = response(graph)
        self.services.queries.path.return_value = response(
            {**graph, "paths": [GraphPath(("alpha","beta"),("arc",),1)], "shortest_guaranteed": True,
             "evidence_coverage": [{"elements": [{"identifier":"arc","kind":"relationship",
                 "classification":"indirect_provenance","direct_span_count":0,"document_count":1,
                 "observation_count":0}], "counts": {"indirect_provenance":1}}]})
        visual = self.client.get(f"{BASE}/graph/visualization", params={"entity":"alpha"})
        self.assertEqual(visual.json()["data"]["edges"][0]["partition"], "factual")
        found = self.client.post(f"{BASE}/graph/paths", json={"start":"alpha","target":"beta","include_coverage":True})
        self.assertEqual(found.status_code, 200)
        self.assertEqual(found.json()["data"]["paths"][0]["edge_ids"], ["arc"])
        self.assertEqual(found.json()["data"]["evidence_coverage"][0]["counts"], {"indirect_provenance":1})

    def test_intelligence_routes_delegate_and_keep_classification(self):
        routes = {"advisor":"advise", "checklist":"checklist", "temporal":"temporal",
                  "technology":"technology", "impact":"impact", "uncertainty":"uncertainty"}
        for route, method in routes.items():
            with self.subTest(route=route):
                handler = getattr(self.services.intelligence, method)
                handler.return_value = response({"feature":route, "subject":self.alpha, "gaps":[],
                                                 "items":[{"classification":"fixture_derived", "review_required":True}]})
                if route == "technology":
                    result = self.client.post(f"{BASE}/intelligence/{route}", json={"entities":["a","b"]})
                else:
                    key = {"impact":"subsystem","uncertainty":"identifier"}.get(route,"entity")
                    result = self.client.get(f"{BASE}/intelligence/{route}", params={key:"fixture"})
                self.assertEqual(result.status_code, 200)
                item, = result.json()["data"]["items"]
                self.assertEqual((item["classification"],item["review_required"]), ("fixture_derived", True))
                handler.assert_called_once()
        self.services.patterns.discover.return_value = response(
            {"patterns": [],"documented_failure_count":1,"limitations":["Fixture limit"]}, "insufficient_evidence")
        result = self.client.get(f"{BASE}/intelligence/patterns")
        self.assertEqual(result.json()["status"], "insufficient_evidence")
        self.services.patterns.discover.assert_called_once_with(subsystem=None)

    def test_chat_round_trips_context_and_uses_service_fallback(self):
        initial = Context(("alpha",), "profile")
        answer = AssistantAnswer("answered","profile","Fixture answer",(),{},(),(),(),initial,
                                 "deterministic","fallback",0,1,0,1)
        self.services.assistant.answer.return_value = answer
        first = self.client.post(f"{BASE}/chat", json={"question":"Describe Fixture Alpha."})
        self.assertEqual(first.status_code, 200)
        follow = self.client.post(f"{BASE}/chat", json={"question":"And its launch date?",
                                                         "context":first.json()["context"]})
        self.assertEqual(follow.json()["provider_status"], "fallback")
        self.services.assistant.answer.assert_called_with("And its launch date?", initial)
        invalid = self.client.post(f"{BASE}/chat", json={"question":"test", "provider":"external",
                                                           "context":{"intent":"__class__"}})
        self.assertEqual(invalid.status_code, 422)

    def test_candidate_evidence_and_conflicts_stay_in_review_views(self):
        claim = GraphNode("claim-fixture",None,"Fixture claim","EngineeringClaim","pending_review",(),(),None,None)
        coverage = {"classification":"missing","direct_span_count":0,"document_count":0,"observation_count":0}
        self.services.queries.evidence.return_value = response(
            {"target":claim,"coverage":coverage,"citations":[],"missing_references":[]})
        self.services.queries.conflicts.return_value = response(
            {"target":claim,"unresolved_findings":[],"missing_references":[]})
        audit = self.client.get(f"{BASE}/evidence/claim-fixture",params={"kind":"claim"})
        self.assertEqual(audit.json()["data"]["target"]["verification_status"], "pending_review")
        self.assertEqual(self.client.get(f"{BASE}/conflicts/claim-fixture?kind=claim").status_code, 200)

    def test_health_and_safe_database_failure(self):
        self.services.ready.return_value = {"status":"ready","database_version":"5.fixture"}
        self.assertEqual(self.client.get(f"{BASE}/health/live").json(), {"status":"alive"})
        self.assertEqual(self.client.get(f"{BASE}/health/ready").json()["status"], "ready")
        self.services.ready.side_effect = DatabaseError("authentication","fixture-secret")
        failed = self.client.get(f"{BASE}/health/ready")
        self.assertEqual(failed.status_code,503)
        self.assertNotIn("fixture-secret",failed.text)
        self.services.queries.dashboard.side_effect = DatabaseError("timeout","fixture-private")
        self.assertEqual(self.client.get(f"{BASE}/dashboard/stats").status_code,504)

    def test_openapi_cors_and_connection_lifespan(self):
        spec = self.client.get("/openapi.json").json()
        self.assertEqual(spec["info"]["version"], "1.0.0")
        self.assertEqual(len(spec["paths"]), 20)
        self.assertEqual(spec["paths"][f"{BASE}/chat"]["post"]["responses"]["422"]["content"]
                         ["application/json"]["schema"]["$ref"], "#/components/schemas/ErrorResponse")
        headers = {"Access-Control-Request-Method":"GET","Origin":"http://localhost:5173"}
        self.assertEqual(self.client.options(f"{BASE}/health/live",headers=headers).headers[
            "access-control-allow-origin"], "http://localhost:5173")
        denied = self.client.options(f"{BASE}/health/live",headers={**headers,"Origin":"https://example.org"})
        self.assertNotIn("access-control-allow-origin",denied.headers)
        self.assertEqual(self.events,["open"])
        self.stack.close()
        self.assertEqual(self.events,["open","close"])

    def test_disallows_wildcard_origins_and_invalid_limits(self):
        for values in ({"ASTRA_API_CORS_ORIGINS":"*"},{"ASTRA_API_QUERY_TIMEOUT":"90"},
                       {"ASTRA_API_ENABLE_GEMINI":"maybe"}):
            with self.subTest(values=values), self.assertRaises(ConfigError):
                load_settings(Path("backend/nonexistent.env"), values)
