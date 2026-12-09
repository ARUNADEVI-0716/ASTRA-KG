"""Export an explicit field-level projection of the development graph for M10."""

import argparse
from collections import Counter
import json
import re
from pathlib import Path

from knowledge_graph.import_validator import load_snapshot
from pipeline.integration.graph_builder import Graph, add_conflicts, document
from pipeline.integration.graph_exporter import export
from pipeline.integration.graph_validator import validate

from pipeline.integration.graph_schema import stable_id
from pipeline.integration.public_graph_sources import (
    ESA_REFERENCES, ISRO_FIELDS, ISRO_PAGES, public_identity, read_csv, wikidata_projection,
)

MCO = "astra-a99309d05a6221dcf0fda721"
MGS = "reviewed-c977b86687c9666c152708cf"
C2 = "astra-08417c20b802d67084152ecb"
C3 = "astra-22fce377065ae29cb91d89eb"
ROSETTA = "astra-1ef1e3586555e235795aa9ca"
LVM3 = "astra-public-lvm3"
NAV = "subsystem-bde2cab86b5f9d97019f4f42"
FAILURE = "seed-failure:F001"
LESSON = "seed-lesson:L001"
CHECK = "verification-f86eaf99c96e022c0c32d5b3"

SOURCES = {
    "nasa-mco": ("NASA", "Mars Climate Orbiter mission", "https://science.nasa.gov/mission/mars-climate-orbiter/"),
    "nasa-mgs": ("NASA", "Mars Global Surveyor mission", "https://science.nasa.gov/mission/mars-global-surveyor/"),
    "isro-lvm3": ("ISRO", "LVM3 launch records", "https://www.isro.gov.in/ISRO_EN/LVM3_Launchers.html"),
    "Q48572": ("Wikidata", "Rosetta structured record", "https://www.wikidata.org/wiki/Q48572"),
    "Q325065": ("Wikidata", "Chandrayaan-2 structured record", "https://www.wikidata.org/wiki/Q325065"),
}

MISSIONS = {
    MCO: ("Mars Climate Orbiter", ("nasa-mco", {"launch_date": "1998-12-11"})),
    MGS: ("Mars Global Surveyor", ("nasa-mgs", {"launch_date": "1996-11-07"})),
    C2: ("Chandrayaan-2", ("isro-lvm3", {"launch_date": "2019-07-22", "launch_vehicle": "LVM3"}),
         ("Q325065", {"launch_date": "2019-07-22"})),
    C3: ("Chandrayaan-3", ("isro-lvm3", {"launch_date": "2023-07-14", "launch_vehicle": "LVM3"})),
    ROSETTA: ("Rosetta", ("Q48572", {"launch_date": "2004-03-02", "operating_agency": "European Space Agency"})),
}


def build_public(original, source_dir=None):
    """Retain approved identifiers but never copy development properties or excerpts."""
    graph = Graph(original.schema)
    for key, (publisher, title, url) in SOURCES.items():
        document(graph, key, "public_reference", title, url, publisher=publisher)

    def node(key, label, name, *sources, canonical=False, new=False, **fields):
        if not new and original.nodes.get(key, {}).get("node_label") != label:
            raise ValueError(f"Reviewed identity no longer present: {key}")
        if canonical:
            graph.expected_canonical_ids.add(key)
        graph.node(key, label, name, fields.pop("status", "source_attributed"),
                   canonical_id=key if canonical else "", source_ids=sources, **fields)

    def link(start, kind, end, source, *, partition="factual", evidence=(), status=None):
        graph.edge(start, kind, end, status or ("derived" if partition == "derived" else "source_attributed"),
                   partition, "m10_field_review", "Field-level publication allowlist",
                   records=[source], evidence=evidence)

    def observe(key, source, source_record, values, *, retrieval="", raw_date=""):
        identifier = stable_id("public-observation", key, source, source_record)
        url = graph.nodes[source]["provenance_reference"][0]["url"]
        observation = dict(observation_id=identifier, canonical_entity_id=key,
                           source_record_id=source_record, url=url, source_urls=[url], values=values)
        if retrieval:
            observation["retrieved_at"] = retrieval
        if raw_date:
            observation["source_date_text"] = raw_date
        graph.source_records.add(source_record)
        graph.nodes[key]["source_ids"] = sorted(set(graph.nodes[key]["source_ids"]) | {source})
        graph.node(identifier, "SourceObservation", f"{graph.nodes[key]['name']} structured observation",
                   "source_observed", source_ids=[source], provenance=[{"url": url}],
                   observation=observation)
        link(key, "HAS_OBSERVATION", identifier, source, evidence=[identifier])
        return observation

    for key, (name, *observations) in MISSIONS.items():
        if source_dir is not None and key == ROSETTA:
            continue  # Verified independently via the ESA identity crosswalk below.
        node(key, "Mission", name, canonical=True)
        for source, values in observations:
            if source_dir is not None and source == "Q325065":
                continue  # Use the actual consolidated source record.
            observe(key, source, source, {field: [value] for field, value in values.items()})

    if source_dir is not None:
        expand_sources(graph, original, source_dir, node, observe, link)

    node(LVM3, "LaunchVehicle", "LVM3", "isro-lvm3", canonical=True, new=True)
    for mission in (C2, C3):
        link(mission, "LAUNCHED_BY", LVM3, "isro-lvm3")

    node(NAV, "Subsystem", "Navigation", "nasa-mco")
    node(FAILURE, "FailureEvent", "Mars Climate Orbiter loss", "nasa-mco",
         description="NASA attributes the navigation error to incompatible units in ground software.")
    node("public-mco-unit-mismatch", "FailureCause", "Ground software unit mismatch", "nasa-mco", new=True)
    node(LESSON, "EngineeringLesson", "Check units across navigation interfaces", "nasa-mco",
         status=original.nodes[LESSON]["verification_status"])
    node(CHECK, "VerificationActivity", "Test unit conversions across interface boundaries", "nasa-mco",
         status=original.nodes[CHECK]["verification_status"])
    for start, kind, end in [
        (MCO, "EXPERIENCED_FAILURE", FAILURE),
        (FAILURE, "AFFECTS_SUBSYSTEM", NAV),
        (FAILURE, "CAUSED_BY", "public-mco-unit-mismatch"),
        ("nasa-mco", "DOCUMENTS", FAILURE),
    ]:
        link(start, kind, end, "nasa-mco")
    for start, kind, end in [
        (FAILURE, "HAS_LESSON", LESSON),
        (LESSON, "DERIVED_FROM", "nasa-mco"),
        (LESSON, "REQUIRES_VERIFICATION", CHECK),
    ]:
        link(start, kind, end, "nasa-mco", partition="derived")
    if source_dir is not None:
        expand_failures(graph, node, link, observe)
    return graph


def expand_sources(graph, original, directory, node, observe, link):
    mapping = {row["source_record_id"]: row["canonical_entity_id"]
               for row in read_csv(directory, "entity_source_mapping.csv")}
    graph.input_counts.update(wikidata=0, isro=0, esa_direct=0, esa_independent=0)

    def source_for(url, publisher, name):
        source = url.rsplit("/", 1)[-1] if publisher == "Wikidata" else stable_id("public-source", url)
        if source not in graph.nodes:
            document(graph, source, "public_reference", name, url, publisher=publisher)
        return source

    def entity(key, label, name):
        if key not in graph.nodes:
            node(key, label, name, canonical=True, new=key not in original.nodes)

    for row in read_csv(directory, "wikidata_missions.csv"):
        qid, url, names, values = wikidata_projection(row)
        source = source_for(url, "Wikidata", f"Wikidata {qid}")
        key = public_identity("wikidata", qid, mapping, original, "Mission")
        entity(key, "Mission", names[0] if names else qid)
        if names:
            values["mission_name"] = names
        observe(key, source, qid, values, retrieval=row["retrieved_at"])
        graph.input_counts["wikidata"] += 1

        for vehicle in json.loads(row["launch_vehicle"] or "[]"):
            if not re.fullmatch(r"https?://www.wikidata.org/entity/Q[1-9][0-9]*", vehicle["value"]):
                continue
            target = stable_id("astra-public", "wikidata-vehicle", vehicle["value"].split("/")[-1])
            entity(target, "LaunchVehicle", vehicle.get("label") or vehicle["value"].split("/")[-1])
            graph.nodes[target]["source_ids"] = sorted(set(graph.nodes[target]["source_ids"]) | {source})
            link(key, "LAUNCHED_BY", target, source)

    for row in read_csv(directory, "isro_missions.csv"):
        record = row["isro_record_id"]
        label = "LaunchEvent" if row["source_type"] == "launch_listing" else "Mission"
        key = public_identity("isro", record, mapping, original, label)
        entity(key, label, row["mission_name"])
        retained = []
        for index, item in enumerate(json.loads(row["source_observations"])):
            url = item["official_source_url"]
            if url not in ISRO_PAGES:
                continue
            source = source_for(url, "ISRO", f"ISRO {url.rsplit('/', 1)[-1].removesuffix('.html')}")
            values = {field: value if isinstance(value, list) else [value]
                      for field in ISRO_FIELDS if (value := item.get(field))}
            observation = observe(key, source, f"isro:{record}:{index}", values,
                                  retrieval=item.get("retrieved_at", ""), raw_date=item.get("source_date_text", ""))
            retained.append(observation)
        graph.input_counts["isro"] += bool(retained)
        # This exact pair is a known listing date-format issue, not a contradiction.
        if record == "isro-237c7af15e7da5255dbd":
            sides = [{**{field: item[field] for field in ("observation_id", "source_record_id", "url")},
                      "value": item["values"]["launch_date"][0]}
                     for item in retained if item.get("source_date_text") in ("11-05-2013", "November 05, 2013")]
            if len(sides) == 2 and {side["value"] for side in sides} == {"2013-05-11", "2013-11-05"}:
                add_conflicts(graph, [{"canonical_entity_id": key, "field": "launch_date",
                                       "finding": "ambiguous_format", "left": json.dumps(sides[0]),
                                       "right": json.dumps(sides[1])}])

    for row in read_csv(directory, "esa_missions.csv"):
        record = row["esa_record_id"]
        approved = ESA_REFERENCES.get(record.removeprefix("esa-"))
        if not approved:
            continue
        name, url, fields = approved
        label = "Lander" if record == "esa-schiaparelli" else "Mission"
        key = public_identity("esa", record, mapping, original, label)
        publisher = "Wikidata" if url.startswith("https://www.wikidata.org/") else "NASA"
        source = source_for(url, publisher, f"{publisher} reference for {name}")
        entity(key, label, name)
        observe(key, source, f"{source}:{record}", {field: [value] for field, value in fields.items()})
        graph.input_counts["esa_independent"] += 1



def expand_failures(graph, node, link, observe):
    """Attach independently documented events to one mission representation each."""
    noaa = "reviewed-ffa024e7c13a1144eba73a15"
    sts = "reviewed-01a57d0e45803baeaf3ac839"
    tss = "reviewed-4e1f94d3e658cd3669eb5f9b"
    exomars = "reviewed-066cc8df298101237230d045"
    schiaparelli = "astra-2fa4015f2de0b59f97d20b67"
    eos09 = "astra-public-eos-09"
    gsat = "astra-public-gsat-5p"
    eos03 = "astra-cefffc79dc6af9b1571ba411"
    irs = "astra-28285ef8789534f79348fc57"
    references = {
        "noaa-13": ("NOAA", "NOAA polar orbiter user guide", "https://www.cpc.ncep.noaa.gov/products/stratosphere/strat_a_f/NOAA-L.pdf#page=26"),
        "nasa-sts75": ("NASA", "STS-75 mission", "https://www.nasa.gov/mission/sts-75/"),
        "nasa-exomars": ("NASA", "ExoMars mission overview", "https://science.nasa.gov/mission/tgo/"),
        "nasa-schiaparelli": ("NASA", "Planetary entry vehicles technical reference", "https://ntrs.nasa.gov/citations/20220010761"),
        "isro-eos09": ("ISRO", "PSLV-C61 mission account", "https://www.isro.gov.in/ISRO_EN/Mission_PSLV_C61_EOS_09.html"),
        "isro-eos03": ("ISRO", "GSLV-F10 mission account", "https://www.isro.gov.in/GSLV-F10_EOS-03.html"),
        "isro-gsat-5p": ("ISRO", "GSLV launch index", "https://www.isro.gov.in/ISRO_EN/GSLV_Launchers.html"),
        "isro-irs-1e": ("ISRO", "Earth observation satellite index", "https://www.isro.gov.in/ISRO_EN/EarthObservationSatellites.html"),
    }
    for source, (publisher, title, url) in references.items():
        document(graph, source, "public_reference", title, url, publisher=publisher)
    for key, name, source, launch_date in [
        (noaa, "NOAA-13", "noaa-13", "1993-08-09"),
        (sts, "STS-75", "nasa-sts75", "1996-02-22"),
        (exomars, "ExoMars 2016", "nasa-exomars", "2016-03-14"),
        (eos09, "EOS-09", "isro-eos09", "2025-05-18"),
        (gsat, "GSAT-5P", "isro-gsat-5p", "2010-12-25"),
    ]:
        if key not in graph.nodes:
            node(key, "Mission", name, source, canonical=True, new=key in {eos09, gsat})
        observe(key, source, source, {"launch_date": [launch_date]})
    node(tss, "Spacecraft", "TSS-1R", "nasa-sts75", canonical=True)
    link(tss, "PART_OF", sts, "nasa-sts75", status="confirmed")
    link(schiaparelli, "PART_OF", exomars, "nasa-exomars", status="confirmed")
    for key, launch, source in [
        (eos09, "astra-d01c0ad1e4997dc06312e583", "isro-eos09"),
        (eos03, "astra-911146b6e69a610df064e0b7", "isro-eos03"),
        (gsat, "astra-c2878e47e1a19deaa2b0382a", "isro-gsat-5p"),
        (irs, "astra-dad6b7bad3c760ae64802d2f", "isro-irs-1e"),
    ]:
        link(key, "ASSOCIATED_WITH_LAUNCH", launch, source)

    events = (
        (MGS, "mgs-contact", "Mars Global Surveyor loss of contact", "nasa-mgs",
         "Mars Global Surveyor stopped communicating in November 2006.", None),
        (noaa, "noaa-contact", "NOAA-13 loss of contact", "noaa-13",
         "NOAA reported a power anomaly in August 1993 and unsuccessful attempts to contact the spacecraft.", None),
        (tss, "tss-tether", "TSS-1R tether separation", "nasa-sts75",
         "The tether separated during deployment, releasing the satellite during STS-75.", None),
        (schiaparelli, "schiaparelli-landing", "Schiaparelli landing failure", "nasa-schiaparelli",
         "A measurement and navigation anomaly occurred during descent before impact on Mars.", NAV),
        (eos09, "eos09-launch", "EOS-09 launch failure", "isro-eos09",
         "The launch did not deliver EOS-09 after an abnormal observation during PSLV-C61's third stage.", None),
        (eos03, "eos03-launch", "EOS-03 launch failure", "isro-eos03",
         "The cryogenic upper stage did not ignite during GSLV-F10.", None),
        (gsat, "gsat5p-launch", "GSAT-5P launch failure", "isro-gsat-5p",
         "ISRO lists the GSLV-F06 launch carrying GSAT-5P as unsuccessful.", None),
        (irs, "irs1e-launch", "IRS-1E launch failure", "isro-irs-1e",
         "ISRO lists the PSLV-D1 launch of IRS-1E as unsuccessful.", None),
    )
    for mission, slug, name, source, summary, subsystem in events:
        event = f"astra-public-failure-{slug}"
        node(event, "FailureEvent", name, source, new=True, description=summary)
        link(mission, "EXPERIENCED_FAILURE", event, source)
        link(source, "DOCUMENTS", event, source)
        if subsystem:
            link(event, "AFFECTS_SUBSYSTEM", subsystem, source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/processed/graph"))
    parser.add_argument("--output", type=Path, default=Path("data/public_graph"))
    parser.add_argument("--sources", type=Path, default=Path("data/processed"))
    args = parser.parse_args()
    original = load_snapshot(args.input).graph
    public = build_public(original, args.sources)
    report = validate(public)
    if report["errors"]:
        parser.error("; ".join(report["errors"]))
    args.output.mkdir(parents=True, exist_ok=False)
    export(public, args.output)
    snapshot = load_snapshot(args.output)
    print(json.dumps({
        "source_rows": public.input_counts,
        "nodes": len(public.nodes), "relationships": len(public.edges),
        "labels": Counter(row["node_label"] for row in public.nodes.values()),
        "partitions": Counter(row["partition"] for row in public.edges.values()),
        "original_nodes_excluded": len(original.nodes.keys() - public.nodes.keys()),
        "original_edges_excluded": len(original.edges.keys() - public.edges.keys()),
        "run_id": snapshot.run_id,
    }, indent=2))


if __name__ == "__main__":
    main()
