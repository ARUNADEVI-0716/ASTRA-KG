"""Build the independently authored fictional deployment demo and export it offline."""

import argparse
from pathlib import Path
import json

from knowledge_graph.import_validator import load_snapshot
from pipeline.integration.graph_builder import Graph, add_claim, add_conflicts, document
from pipeline.integration.graph_exporter import export
from pipeline.integration.graph_validator import validate


OUTPUT = Path("data/demo_graph")
BASE = "https://example.org/astra-demo/"


def build_demo():
    """Use only the fictional records declared here. Development data is never read."""
    graph = Graph()

    def entity(key, label, name, source):
        graph.expected_canonical_ids.add(key)
        return graph.node(key, label, "Fictional " + name, "source_attributed", canonical_id=key,
                          description="Synthetic ASTRA-KG exercise. No historical assertion.",
                          source_ids=[source], resolution_status="Matched", synthetic=True)

    def link(start, kind, end, source, *, partition="factual", evidence=()):
        graph.edge(start, kind, end, "derived" if partition == "derived" else "source_attributed",
                   partition, "fictional_demo", "Original fictional teaching exercise.",
                   records=[source], evidence=evidence)

    def observation(mission, key, source, **values):
        row = {"observation_id": key, "canonical_entity_id": mission, "source_record_id": source,
               "url": BASE + source, "source_urls": [], "values": {k:[v] for k,v in values.items()}}
        graph.node(key, "SourceObservation", "Fictional observation " + key, "source_observed",
                   source_ids=[source], provenance=[{"url": row["url"]}], observation=row, synthetic=True)
        link(mission,"HAS_OBSERVATION",key,source,evidence=[key])
        return {"observation_id":key,"source_record_id":source,"url":row["url"],
                "value":values.get("mission_end_date")}

    text_a = "In this fictional exercise, Survey Arc lost guidance telemetry during a simulated calibration step."
    text_b = "In this fictional exercise, Relay Arc observed stale guidance telemetry during a simulated handover."
    candidate_text = "An unverified fictional suggestion attributes a guidance interruption to an omitted reset."
    doc_a = document(graph,"demo-source-a","synthetic","Fictional Survey exercise log",
                     BASE+"demo-source-a",description=text_a,synthetic=True)
    doc_b = document(graph,"demo-source-b","synthetic","Fictional Relay exercise log",
                     BASE+"demo-source-b",description=text_b,synthetic=True)
    doc_c = document(graph,"demo-source-c","synthetic","Fictional alternate closure log",
                     BASE+"demo-source-c",description=candidate_text,synthetic=True)
    mission_a = entity("demo-survey","Mission","Survey Arc",doc_a)
    mission_b = entity("demo-relay","Mission","Relay Arc",doc_b)
    launcher = entity("demo-launcher","LaunchVehicle","Arc Lifter",doc_a)
    subsystem = entity("demo-guidance","Subsystem","Arc Guidance",doc_a)
    left = observation(mission_a,"demo-obs-a",doc_a,launch_date="2041-05-04",mission_end_date="2041-06-10",
                       classification="Fictional orbital exercise")
    observation(mission_a,"demo-obs-year",doc_a,launch_date="2041")
    right = observation(mission_a,"demo-obs-c",doc_c,mission_end_date="2041-06-12")
    observation(mission_b,"demo-obs-b",doc_b,launch_date="2043-07-09",classification="Fictional orbital exercise")
    add_conflicts(graph,[{"canonical_entity_id":mission_a,"field":"mission_end_date",
                          "finding":"potential_contradiction","left":json.dumps(left),"right":json.dumps(right)}])
    for suffix,mission,source,text,action in [
        ("a",mission_a,doc_a,text_a,"Fictional check: record a simulated calibration telemetry interruption."),
        ("b",mission_b,doc_b,text_b,"Fictional check: review stale telemetry during a simulated handover."),
    ]:
        span = graph.node("demo-span-"+suffix,"EvidenceSpan","Fictional original excerpt "+suffix,"source_observed",
                          description=text,source_ids=[source],synthetic=True,
                          provenance=[{"source_field":"description","source_url":BASE+source,
                                       "start":0,"end":len(text),"extraction_method":"fictional_fixture"}])
        event = graph.node("demo-event-"+suffix,"FailureEvent","Fictional guidance interruption "+suffix,
                           "source_attributed",source_ids=[source],description=text,synthetic=True,
                           provenance=[{"source_record_id":source,"evidence_span_id":span}])
        lesson = graph.node("demo-lesson-"+suffix,"EngineeringLesson","Fictional telemetry continuity lesson "+suffix,
                            "derived; review required",source_ids=[source],synthetic=True)
        task = graph.node("demo-task-"+suffix,"VerificationActivity",action,"derived; review required",
                          source_ids=[source],synthetic=True)
        link(source,"DOCUMENTS",span,source,evidence=[span])
        link(mission,"EXPERIENCED_FAILURE",event,source,evidence=[span])
        link(event,"AFFECTS_SUBSYSTEM",subsystem,source,evidence=[span])
        link(mission,"LAUNCHED_BY",launcher,source)
        link(event,"HAS_LESSON",lesson,source,partition="derived",evidence=[span])
        link(lesson,"DERIVED_FROM",source,source,partition="derived")
        link(lesson,"REQUIRES_VERIFICATION",task,source,partition="derived")
    add_claim(graph,"demo-claim-a",doc_c,"pending_review",candidate_text,
              {"source_field":"description","source_url":BASE+doc_c,"start":0,"end":len(candidate_text),
               "extraction_method":"fictional_fixture"},valid=True,synthetic=True)
    return graph


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    graph = build_demo()
    checks = validate(graph)
    if checks["errors"]:
        parser.error("; ".join(checks["errors"]))
    # A new directory is required to avoid replacing an existing snapshot.
    args.output.mkdir(parents=True, exist_ok=False)
    export(graph,args.output)
    snapshot = load_snapshot(args.output)
    print(json.dumps({"nodes":len(graph.nodes),"relationships":len(graph.edges),
                      "warnings":checks["warnings"],"run_id":snapshot.run_id}))


if __name__ == "__main__":
    main()
