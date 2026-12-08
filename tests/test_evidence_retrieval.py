from dataclasses import asdict
from io import StringIO
import json
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import MagicMock, patch

from knowledge_graph import evidence as ev, query_cli
from knowledge_graph.query_models import GraphPath
from knowledge_graph.query_service import QueryService


def node(key, label, *, refs=(), sources=(), status="source_attributed", text=None, **properties):
    return dict(node_id=key, node_label=label, name="Fictional source" if label == "SourceDocument" else key,
                verification_status=status, source_ids=list(sources), description=text,
                provenance_reference=json.dumps(refs), properties=json.dumps(properties))


def edge(key, source, dest, rel, *, partition="factual", status="source_attributed", evidence=(), sources=()):
    return dict(edge_id=key, source_node_id=source, target_node_id=dest, relationship_type=rel,
                partition=partition, verification_status=status, evidence_ids=evidence, source_record_ids=sources)


class Result:
    def __init__(self, rows):
        self.rows = rows

    def data(self):
        return self.rows


class Fixture:
    def __init__(self):
        self.doc = node("doc", "SourceDocument", refs=[{"url": "https://example.org/fixture"}])
        self.span = node("span", "EvidenceSpan", refs=[{"page_number": 8, "start": 10, "end": 22,
                         "source_document_url": "https://example.org/fixture.pdf"}],
                         sources=["doc"], text="fiction text", status="source_observed")
        self.claim = node("ntrs_evidence:fixture", "EngineeringClaim", evidence_span_id="span",
                          status="candidate_unverified")
        self.entity = node("mission", "Mission", sources=["record"])
        self.isolated = node("isolated", "Mission")
        self.left = self.observation("obs-a", "record", "2031")
        self.right = self.observation("obs-b", "another", "2032")
        self.conflict = node("conflict", "ConflictFinding", status="unresolved", conflict={
            "left": {"observation_id": "obs-a", "value": "2031"},
            "right": {"observation_id": "obs-b", "value": "2032"},
            "field": "launch_date", "finding": "potential_contradiction",
        })
        self.nodes = {item["node_id"]:item for item in
                      (self.doc,self.span,self.claim,self.entity,self.isolated,self.left,self.right,self.conflict)}
        self.support = edge("supports", self.claim["node_id"], "span", "SUPPORTED_BY", partition="candidate",
                            status="candidate_unverified", evidence=["span"], sources=["doc"])
        self.documents = edge("documents", "doc", "span", "DOCUMENTS")
        self.observed = edge("observed", "mission", "obs-a", "HAS_OBSERVATION",
                             evidence=["obs-a", "missing-span"], sources=["record"])
        self.edges = {item["edge_id"]:item for item in (self.support,self.documents,self.observed)}

    def observation(self, key, record, value):
        return node(key, "SourceObservation", sources=[record], observation={
            "observation_id":key, "source_record_id":record, "url":"https://example.org/fixture",
            "source_urls":[], "values":{"launch_date":[value]}})

    def run(self, statement, **kwargs):
        if statement == ev.NODES:
            return Result([{"node": self.nodes[key]} for key in kwargs["ids"] if key in self.nodes])
        if statement == ev.EDGE:
            return Result([{"edge":self.edges[kwargs["id"]]}] if kwargs["id"] in self.edges else [])
        if statement == ev.LINKS:
            links = {"mission":[(self.observed,self.left)], self.claim["node_id"]:[(self.support,self.span)],
                     "span":[(self.documents,self.doc)]}
            return Result([{"edge": e, "node": n} for e,n in links.get(kwargs["id"],[])])
        if statement == ev.SOURCE_RECORDS:
            return Result([{"node":n} for n in (self.left,self.right)
                           if set(n["source_ids"]).intersection(kwargs["ids"])])
        if statement == ev.OBSERVATION_DOCUMENTS:
            return Result([{"node": self.doc}])
        if statement == ev.CONFLICTS:
            return Result([{"node":self.conflict}] if "obs-a" in kwargs["observations"] else [])
        raise AssertionError("Unexpected Cypher")


class EvidenceTests(TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.connection = MagicMock()
        self.connection.execute_read.side_effect = lambda callback: callback(self.fixture)
        self.service = QueryService(self.connection)

    def test_claim_span_document_chain_and_citation(self):
        result = self.service.provenance("fixture", kind="claim")
        self.assertEqual(result.metadata.policy, "provenance_audit")
        self.assertEqual(result.data["coverage"]["classification"], "direct_evidence")
        self.assertEqual({edge.relationship_type for edge in result.data["links"]}, {"SUPPORTED_BY","DOCUMENTS"})
        cite, = result.data["citations"]
        self.assertEqual((cite.document_id,cite.title,cite.page_number,cite.start_offset,cite.end_offset),
                         ("doc","Fictional source",8,10,22))
        self.assertEqual(cite.url,"https://example.org/fixture.pdf")
        self.assertEqual(cite.document_url,"https://example.org/fixture")
        self.assertEqual(cite.verification_status,"candidate_unverified")
        self.assertIn("source_field",cite.unavailable_fields)
        self.assertEqual(json.loads(json.dumps(asdict(result)))["status"],"ok")
        self.connection.execute_write.assert_not_called()

    def test_observation_joins_document_without_fabricating_excerpt(self):
        result = self.service.provenance("mission")
        citation, = result.data["citations"]
        self.assertEqual(result.data["coverage"]["classification"], "indirect_provenance")
        self.assertEqual(result.data["observation_document_matches"],{"obs-a":["doc"]})
        self.assertEqual(citation.title,"Fictional source")
        self.assertIsNone(citation.excerpt)
        self.assertIn("page_number", citation.unavailable_fields)

    def test_relationship_missing_evidence_and_empty_node(self):
        result = self.service.evidence("observed",kind="relationship")
        self.assertEqual(result.data["coverage"]["direct_span_count"],0)
        self.assertIn({"reference_id":"missing-span","reason":"missing_evidence"},result.data["missing_references"])
        self.assertEqual(self.service.evidence("isolated").data["coverage"]["classification"],"missing")
        self.assertEqual(self.service.evidence("does-not-exist").status,"not_found")

    def test_conflicting_values_remain_unresolved(self):
        finding,=self.service.conflicts("mission").data["unresolved_findings"]
        self.assertEqual(finding["verification_status"],"unresolved")
        self.assertEqual([side["stored_reference"]["value"] for side in finding["sides"]],["2031","2032"])
        self.assertEqual([side["observation"]["observation_id"] for side in finding["sides"]],["obs-a","obs-b"])

    def test_coverage_validates_trusted_path_and_counts_each_element(self):
        result=self.service.coverage(GraphPath(("mission","obs-a"),("observed",),1))
        self.assertEqual(result.data["counts"],{"indirect_provenance":3})
        with self.assertRaisesRegex(ValueError,"untrusted"):
            self.service.coverage(GraphPath(("mission","span"),("supports",),1))
        with self.assertRaisesRegex(ValueError,"disconnected"):
            self.service.coverage(GraphPath(("mission","obs-b"),("observed",),1))

    def test_cli_dispatches_evidence_operations(self):
        for command in ("evidence","provenance","conflicts"):
            stream=StringIO()
            with patch.object(query_cli,"load_config"), patch.object(
                    query_cli,"Neo4jConnection"), patch.object(
                    query_cli.QueryService,command,wraps=getattr(self.service, command)) as operation:
                with redirect_stdout(stream):
                    self.assertEqual(query_cli.main([command,"mission","--limit","3"]),0)
                operation.assert_called_once_with(identifier="mission",kind="node",limit=3)
                self.assertEqual(json.loads(stream.getvalue())["status"],"ok")
