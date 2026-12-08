import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.integration.graph_builder import build
from pipeline.integration.graph_exporter import export, run
from pipeline.integration.graph_validator import validate


def write_rows(directory, name, rows, reverse=False):
    path = directory / name
    rows = rows[::-1] if reverse else rows
    with path.open("w", encoding="utf-8", newline="") as stream:
        if name.endswith(".jsonl"):
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        else:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)


def fixture(directory, reverse=False):
    a, b = "seed:M1", "seed:M2"
    rows = []
    observations = []
    for source, key, label, dates in ((a, "astra-m1", 'Étoile, "test"\nreview', ["2032", "2033"]),
                                      (b, "astra-m2", "Synthetic craft", ["2030"])):
        rows.append(dict(canonical_entity_id=key, canonical_name=label, entity_type="mission",
                         source_record_ids=json.dumps([source]), source_count=1, aliases="[]",
                         resolution_status="Unresolved", resolution_method='["source_record"]'))
        for index, date in enumerate(dates):
            observations.append(dict(observation_id=f"{source}:{index}", canonical_entity_id=key,
                                     source_record_id=source, values={"launch_date": [date]},
                                     url="https://example.org/synthetic"))
    write_rows(directory, "canonical_entities.csv", rows, reverse)
    write_rows(directory, "entity_source_mapping.csv", [
        {"source_record_id": a, "canonical_entity_id": "astra-m1"},
        {"source_record_id": b, "canonical_entity_id": "astra-m2"},
    ], reverse)
    write_rows(directory, "entity_observations.jsonl", observations, reverse)
    write_rows(directory, "entity_conflicts.csv", [dict(
        canonical_entity_id="astra-m1", field="launch_date", finding="potential_contradiction",
        left=json.dumps(dict(observation_id=a+":0", source_record_id=a, value="2032")),
        right=json.dumps(dict(observation_id=a+":1", source_record_id=a, value="2033")))])
    write_rows(directory, "sources.csv", [dict(source_id="S1", title="Fictional source",
                                                url="https://example.org/source", publisher="Example")])
    write_rows(directory, "failures.csv", [dict(failure_id="F1", mission_id="M1", mechanism="Fictional mechanism",
                                                 subsystem="", source_id="S1", certainty="documented mechanism")])
    write_rows(directory, "lessons.csv", [dict(lesson_id="L1", failure_id="F1", lesson="Example lesson",
                                                verification_task="", review_status="derived; review required",
                                                source_id="S1")])
    write_rows(directory, "relationships.csv", [
        dict(subject_id="M1", predicate="EXPERIENCED", object_id="F1", source_id="S1",
             review_status="source supported"),
        dict(subject_id="F1", predicate="SUGGESTS_LESSON", object_id="L1", source_id="S1", review_status="derived"),
    ], reverse)
    write_rows(directory, "nasa_ntrs_reports.csv", [
        dict(ntrs_id="fixture", title="Fictional document", ntrs_record_url="https://example.org/document")])
    text = "A fictional evidence excerpt."
    page = dict(evidence_id="p1", source_citation_id="fixture", page_number=1, source_sha256="fixture",
                extracted_text=text)
    write_rows(directory, "nasa_ntrs_pages.jsonl", [page])
    write_rows(directory, "nasa_ntrs_evidence.jsonl", [
        dict(page, evidence_id="e1", page_evidence_id="p1", claim_status="candidate_unverified",
             text_start=0, text_end=len(text))])
    write_rows(directory, "entity_relationship_candidates.csv", [
        dict(subject_id="", canonical_entity_id="astra-m1", source_record_id="ntrs:fixture",
             relationship_type="mentions_entity", link_status="confirmed", matching_method="literal",
             decision_rationale="Synthetic explicit mention", evidence_reference="[]"),
        dict(subject_id="", canonical_entity_id="astra-m2", source_record_id="ntrs_evidence:e1",
             relationship_type="mentions_entity", link_status="confirmed", matching_method="literal",
             decision_rationale="Synthetic explicit mention", evidence_reference="[]"),
    ], reverse)


class GraphBuilderTests(unittest.TestCase):
    def test_partitioning_and_evidence(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            fixture(p)
            graph = build(p, p)
        self.assertFalse(validate(graph)["errors"])
        self.assertEqual(graph.nodes["astra-m1"]["canonical_entity_id"], "astra-m1")
        self.assertEqual(graph.nodes["ntrs_evidence:e1"]["verification_status"], "candidate_unverified")
        self.assertNotIn("FailureCause", {node["node_label"] for node in graph.nodes.values()})
        self.assertNotIn("VerificationActivity", {node["node_label"] for node in graph.nodes.values()})
        self.assertEqual(len(graph.expected_conflicts), 1)
        self.assertEqual({(e["source_node_id"], e["partition"]) for e in graph.edges.values()
                          if e["relationship_type"] == "MENTIONS_ENTITY"},
                         {("ntrs:fixture", "factual"), ("ntrs_evidence:e1", "candidate")})
        self.assertEqual({e["partition"] for e in graph.edges.values() if e["relationship_type"] == "HAS_LESSON"},
                         {"derived"})

    def test_row_order_and_build_determinism(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            fixture(p)
            first = build(p, p)
            fixture(p, reverse=True)
            second = build(p, p)
            self.assertEqual(first.nodes, second.nodes)
            self.assertEqual(first.edges, second.edges)
            self.assertEqual(export(first, p / "a"), export(second, p / "b"))

    def test_invalid_evidence_stops_export_and_preserves_claim(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            fixture(p)
            path = p / "nasa_ntrs_evidence.jsonl"
            row = json.loads(path.read_text(encoding="utf8"))
            row["text_end"] += 1
            write_rows(p, path.name, [row])
            graph = build(p, p)
            self.assertEqual(graph.nodes["ntrs_evidence:e1"]["verification_status"], "candidate_unverified")
            report = run(p, p, p / "out", p / "reports")
            self.assertTrue(any("Invalid NTRS evidence span" in issue for issue in report["errors"]))
            self.assertFalse(report["manifest_verified"])
            self.assertFalse((p / "out/nodes.csv").exists())
