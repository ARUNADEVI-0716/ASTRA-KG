"""Build a conservative canonical registry from local mission observations."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from difflib import SequenceMatcher
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re

from ..collectors._common import ROOT, atomic_output, write_json
from . import normalization as norm
from .conflict_detector import detect
from .source_linker import link_sources


@dataclass(frozen=True)
class Record:
    key: str
    source: str
    label: str
    entity_type: str = "mission"
    dates: tuple = ()
    agencies: tuple = ()
    spacecraft: tuple = ()
    identifier: str = ""
    grouped: bool = False


def decision(a, b, aliases):
    x, y = norm.name(a.label), norm.name(b.label)
    score = round(SequenceMatcher(None, x, y, autojunk=False).ratio(), 3)
    linked_alias = aliases.get(frozenset((x, y)))
    shared_id = bool(a.identifier and a.identifier == b.identifier)
    if not (shared_id or linked_alias or x == y or score >= .79):
        return None
    support, conflicts = [], []
    if shared_id:
        support.append("shared identifier")
    if x == y:
        support.append("exact normalized name")
    if linked_alias:
        support.append({"alias_provenance": linked_alias})
    if a.entity_type != b.entity_type:
        conflicts.append("different entity types")
    if a.grouped or b.grouped:
        conflicts.append("grouped listing")
    nums = lambda value: re.findall(r"\d+[a-z]*", value)
    if nums(x) and nums(y) and nums(x) != nums(y):
        conflicts.append("different numbered designations")
    if a.identifier and b.identifier and a.identifier != b.identifier:
        conflicts.append("different stable identifiers")
    if a.dates and b.dates:
        if any(norm.dates_overlap(d, e) for d in a.dates for e in b.dates):
            support.append("compatible launch dates")
        else:
            conflicts.append("different launch dates")
    if set(a.agencies) & set(b.agencies):
        support.append("shared agency")
    if set(a.spacecraft) & set(b.spacecraft):
        support.append("shared spacecraft")
    method = ("stable_identifier" if shared_id else "documented_alias" if linked_alias else
              "exact_normalized_name" if x == y else "fuzzy_name")
    if any(item in conflicts for item in ("different entity types", "different numbered designations",
                                          "different stable identifiers")):
        status, rationale = "Distinct", "Identity constraint differs"
    elif conflicts or method == "fuzzy_name":
        status, rationale = "Possible match", "Requires independent identity evidence or conflict review"
    elif (method != "exact_normalized_name" or len(x) >= 7 or len(support) > 1):
        status, rationale = "Matched", "Compatible identity evidence"
    else:
        status, rationale = "Possible match", "Short exact name requires corroboration"
    return dict(left_source_record_id=a.key, right_source_record_id=b.key, matching_method=method,
                support=support, conflicts=conflicts, score=score, status=status, rationale=rationale)


def stable_id(kind, anchor):
    return "astra-" + hashlib.sha256(f"{kind}\0{anchor}".encode()).hexdigest()[:24]


def resolve(records, aliases=None):
    aliases = aliases or {}
    records = sorted(records, key=lambda r: r.key)
    by_id = {record.key: record for record in records}
    if len(by_id) != len(records):
        raise ValueError("Duplicate source record identifiers")
    candidates = {}
    for a, b in combinations(records, 2):
        if row := decision(a, b, aliases):
            candidates[a.key, b.key] = row
    groups = {r.key: {r.key} for r in records}
    qualified = {pair for pair, row in candidates.items() if row["status"] == "Matched"}
    for a, b in sorted(qualified):
        left, right = groups[a], groups[b]
        if left is right:
            continue
        if all(tuple(sorted((x, y))) in qualified for x in left for y in right):
            merged = left | right
            for key in merged:
                groups[key] = merged
    for a, b in sorted(qualified):
        if groups[a] is not groups[b]:
            candidates[a, b].update(status="Possible match",
                                    rationale="Complete-link identity check blocked transitive merge")
    possible = {key for pair, row in candidates.items() if row["status"] == "Possible match"
                for key in pair}
    entities, mapping = [], {}
    priority = {"seed": 0, "esa": 1, "isro": 2, "wikidata": 3}
    for keys in sorted({tuple(sorted(group)) for group in groups.values()}):
        anchor = min((by_id[key] for key in keys), key=lambda r: (priority.get(r.source, 9), r.key))
        entity_id = stable_id(anchor.entity_type, anchor.key)
        for key in keys:
            mapping[key] = entity_id
        methods = sorted({candidates[pair]["matching_method"] for pair in combinations(keys, 2)})
        entities.append(dict(canonical_entity_id=entity_id, canonical_name=anchor.label,
                             entity_type=anchor.entity_type,
                             aliases=sorted({by_id[key].label for key in keys} - {anchor.label}),
                             source_record_ids=list(keys), source_count=len(keys),
                             resolution_status=("Matched" if len(keys) > 1 else
                                                "Possible match" if anchor.key in possible else "Unresolved"),
                             resolution_method=methods or ["source_record"]))
    return entities, mapping, list(candidates.values())


CATALOGS = {
    "seed": ("missions.csv", "mission_id", "name"),
    "wikidata": ("wikidata_missions.csv", "wikidata_id", "mission_name"),
    "isro": ("isro_missions.csv", "isro_record_id", "mission_name"),
    "esa": ("esa_missions.csv", "esa_record_id", "mission_name"),
}
FIELD_NAMES = {
    "launch_date": ("launch_date",), "planned_launch_date": ("planned_launch_date",),
    "mission_end_date": ("mission_end_date", "end_date"),
    "mission_status": ("mission_status", "operational_status"),
    "mission_outcome": ("mission_outcome", "outcome"), "launch_vehicle": ("launch_vehicle",),
    "agency": ("agency", "operating_agency", "participating_agencies"),
    "classification": ("mission_category", "mission_type", "type"),
}


def read(directory, filename):
    path = directory / filename
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if filename.endswith(".jsonl"):
            return [json.loads(line) for line in stream if line.strip()]
        return list(csv.DictReader(stream))


def unpack(row, keys):
    return [value for key in keys for value in norm.values(row.get(key, ""))]


def row_type(source, row, label):
    if row.get("source_type") == "launch_listing":
        return "launch_event"
    classification = norm.name(row.get("type", ""))
    if classification == "lander demonstrator" or (
            source == "esa" and norm.name(label) == "schiaparelli"
            and any(field.get("mission_outcome") == "Unsuccessful landing"
                    for obs in json.loads(row.get("source_observations") or "[]")
                    if (field := obs.get("fields", {})))):
        return "lander"
    if source == "esa" and norm.name(label) == "exomars tgo" and norm.values(row.get("spacecraft")):
        return "orbiter"
    if source == "esa" and "rover" in norm.name(" ".join(norm.values(row.get("spacecraft")))):
        return "rover"
    return "mission"


def adapt(source, row):
    _, id_field, name_field = CATALOGS[source]
    labels = norm.values(row[name_field])
    if not row[id_field].strip():
        raise ValueError(f"Missing identity in {source} record")
    label = min(labels, key=lambda item: (norm.name(item), item)) if labels else row[id_field]
    key = source + ":" + row[id_field]
    return Record(key, source, label, row_type(source, row, label),
                  tuple(norm.date_value(value) for value in norm.values(row.get("launch_date"))
                        if norm.date_value(value)),
                  tuple(norm.agency(value) for value in unpack(row, FIELD_NAMES["agency"])),
                  tuple(norm.name(value) for value in norm.values(row.get("spacecraft"))),
                  norm.identifier(row[id_field]) if source == "wikidata" else "",
                  bool(re.search(r"[/&,]|\band\b", label, re.I) and "sentinel" in label.casefold()))


def observations_for(record, row, source_urls):
    for i, obs in enumerate([row, *json.loads(row.get("source_observations") or "[]")]):
        fields = obs.get("fields", obs)
        evidence = {key: unpack(fields, names) for key, names in FIELD_NAMES.items()}
        yield dict(observation_id=f"{record.key}:{i}", source_record_id=record.key,
                   url=obs.get("official_source_url") or row.get("wikidata_source_url") or "",
                   source_urls=source_urls, retrieved_at=obs.get("retrieved_at", row.get("retrieved_at", "")),
                   source_date_text=fields.get("source_date_text", ""),
                   role=fields.get("agency_role") or next((key for key in FIELD_NAMES["agency"]
                                                            if fields.get(key)), ""),
                   original=obs, values=evidence,
                   normalized={"name": norm.name(record.label), "entity_type": record.entity_type,
                               "identifier": record.identifier, "grouped": record.grouped,
                               **{key: [normalizer(value) for value in evidence[key]]
                                  for key, normalizer in (("launch_date", norm.date_value),
                                      ("planned_launch_date", norm.date_value),
                                      ("mission_end_date", norm.date_value), ("agency", norm.agency),
                                      ("classification", norm.category), ("launch_vehicle", norm.vehicle))}})


def build_relationships(entities, mapping, records, observations):
    relationships = []
    by_name = defaultdict(set)
    by_id = {entity["canonical_entity_id"]: entity for entity in entities}
    for entity in entities:
        for label in [entity["canonical_name"], *entity["aliases"]]:
            by_name[norm.name(label)].add(entity["canonical_entity_id"])

    def related(kind, label, reference, identity):
        entity_id = stable_id(kind, identity)
        if entity_id not in by_id:
            by_id[entity_id] = dict(canonical_entity_id=entity_id, canonical_name=label,
                                    entity_type=kind, aliases=[], source_record_ids=[], source_count=0,
                                    resolution_status="Source-supported", resolution_method=["explicit_field"])
            entities.append(by_id[entity_id])
        keys = by_id[entity_id]["source_record_ids"]
        if reference not in keys:
            keys.append(reference)
            by_id[entity_id]["source_count"] = len(keys)
        return entity_id

    def edge(subject, predicate, target, record_id, evidence):
        if subject != target:
            relationships.append(dict(subject_id=subject, relationship_type=predicate,
                                      canonical_entity_id=target, source_record_id=record_id,
                                      matching_method="explicit_source_field", evidence_reference=evidence,
                                      link_status="source_supported",
                                      decision_rationale="Source field supports a relationship between entities"))

    for key, record in sorted(records.items()):
        entity = mapping[key]
        obs = observations[key][0]
        row = obs["original"]
        for observation in observations[key]:
            ref = dict(observation_id=observation["observation_id"], url=observation["url"])
            for field, kind, predicate, normalizer in (
                ("agency", "agency", "agency_participation", norm.agency),
                ("launch_vehicle", "launch_vehicle", "launch_vehicle_observed", norm.vehicle),
            ):
                for label in observation["values"][field]:
                    # An event designation in a vehicle cell does not identify a vehicle model.
                    if kind == "launch_vehicle" and re.search(r"\b(?:pslv|gslv)\s+[cdf]\s*\d", norm.name(label)):
                        continue
                    target = related(kind, label, key, normalizer(label))
                    edge(entity, predicate, target, key, {**ref, "field": field, "role": observation["role"]})
        if record.entity_type == "launch_event":
            labels = record.label.split("/")[1:] + norm.values(row.get("payloads"))
            distinct_labels = {}
            for label in labels:
                label = re.sub(r"\s+(?:mission|payloads|spacecraft)$", "", label.strip(), flags=re.I)
                distinct_labels.setdefault(norm.name(label), label)
            for normalized, label in distinct_labels.items():
                targets = by_name.get(normalized, set()) - {entity}
                if len(targets) == 1:
                    target = next(iter(targets))
                    edge(entity, "launch_association", target, key,
                         {"observation_id": obs["observation_id"], "url": obs["url"], "label": label})
        else:
            raw_spacecraft = row.get("spacecraft")
            components = (json.loads(raw_spacecraft) if raw_spacecraft and raw_spacecraft.startswith("[")
                          else norm.values(raw_spacecraft))
            for item in components:
                label = norm.values([item])[0]
                if norm.name(label) == norm.name(record.label) or re.match(r"\d|four ", label, re.I):
                    continue
                if record.entity_type == "orbiter" and norm.name(record.label).endswith(" tgo"):
                    by_id[entity]["aliases"] = sorted(set(by_id[entity]["aliases"]) | {label})
                    continue
                if record.entity_type == "rover" and norm.name(label).startswith(norm.name(record.label) + " "):
                    by_id[entity]["aliases"] = sorted(set(by_id[entity]["aliases"]) | {label})
                    continue
                stable = norm.identifier(item["value"]) if isinstance(item, dict) else ""
                kind = next((k for k in ("orbiter", "lander", "rover") if k in norm.name(label).split()),
                            "spacecraft")
                target = related(kind, label, key, stable or entity + ":" + norm.name(label))
                edge(entity, "has_spacecraft_observation", target, key,
                     {"observation_id": obs["observation_id"], "url": obs["url"], "field": "spacecraft"})
    # A programme reference and two explicitly named components in the same press source.
    for tgo, lander in ((a, b) for a in records.values() for b in records.values()
                        if a.source == b.source == "esa" and norm.name(a.label) == "exomars tgo"
                        and norm.name(b.label) == "schiaparelli"):
        left = {obs["url"] for obs in observations[tgo.key] if "ExoMars_on_its_way" in obs["url"]}
        right = {obs["url"] for obs in observations[lander.key] if "ExoMars_on_its_way" in obs["url"]}
        if left & right:
            url = min(left & right)
            programme = related("programme", "ExoMars", tgo.key, "exomars")
            related("programme", "ExoMars", lander.key, "exomars")
            launch = related("launch_event", "ExoMars 2016 launch", tgo.key, url)
            related("launch_event", "ExoMars 2016 launch", lander.key, url)
            for record in (tgo, lander):
                edge(programme, "has_component", mapping[record.key], record.key, {"url": url})
                edge(launch, "launch_association", mapping[record.key], record.key, {"url": url})
    return relationships


def nasa_inputs(processed, evaluation):
    ntrs = read(processed, "nasa_ntrs_reports.csv")
    llis = read(processed, "nasa_llis_lessons.csv")
    evidence = read(processed, "nasa_ntrs_evidence.jsonl")
    knowledge = read(processed, "nasa_llis_knowledge.jsonl")
    review = read(evaluation, "nasa_llis_review_results.csv") or read(evaluation, "nasa_llis_knowledge_review.csv")
    decisions = read(evaluation, "nasa_llis_review_decisions.csv")
    inputs = []

    def add(prefix, rows, key, url, fields, status=None):
        for row in sorted(rows, key=lambda r: r[key]):
            inputs.append(dict(source_record_id=f"{prefix}:{row[key]}", url=row.get(url, ""),
                               fields={field: row.get(field, "") for field in fields},
                               review_status=(row.get(status) or row.get("verification_status", ""))
                               if status else ""))

    add("ntrs", ntrs, "ntrs_id", "ntrs_record_url", ("title", "abstract", "mission_references"))
    add("llis", llis, "lesson_id", "original_lesson_url", ("subject", "program_relation", "abstract", "driving_event"))
    add("ntrs_evidence", evidence, "evidence_id", "source_document_url", ("extracted_text",), "claim_status")
    add("llis_claim", review, "evidence_id", "source_url", ("supporting_text",), "review_status")
    counts = dict(ntrs=len(ntrs), llis=len(llis), ntrs_evidence=len(evidence), llis_knowledge=len(knowledge),
                  llis_claim=len(review), llis_review_decisions=len(decisions))
    return inputs, counts


def integrate(processed, evaluation, aliases=None):
    aliases = aliases or {}
    seed_sources = {row["source_id"]: row["url"] for row in read(processed, "sources.csv")}
    original, counts = {}, {}
    for source, (filename, _, _) in CATALOGS.items():
        rows = read(processed, filename)
        counts[source] = len(rows)
        for row in rows:
            record = adapt(source, row)
            if record.key in original:
                raise ValueError(f"Duplicate source record ID: {record.key}")
            original[record.key] = (record, row)
    if not original:
        raise ValueError("No mission records found")
    records = {key: item[0] for key, item in original.items()}
    entities, mapping, candidates = resolve(records.values(), aliases)
    by_entity = defaultdict(lambda: defaultdict(list))
    all_obs = {}
    for key, (record, row) in sorted(original.items()):
        urls = [seed_sources[source_id] for source_id in row.get("source_ids", "").split(";")
                if source_id in seed_sources]
        all_obs[key] = list(observations_for(record, row, urls))
        for obs in all_obs[key]:
            obs["canonical_entity_id"] = mapping[key]
            for field, values in obs["values"].items():
                for value in values:
                    by_entity[mapping[key]][field].append(dict(
                        value=value, **{field: obs[field] for field in
                                       ("observation_id", "source_record_id", "url", "source_date_text", "role", "retrieved_at")}))
    relationships = build_relationships(entities, mapping, records, all_obs)
    nasa, nasa_counts = nasa_inputs(processed, evaluation)
    links, unmatched = link_sources(entities, nasa)
    relationships.extend(dict(subject_id="", **link) for link in links)
    conflicts = detect(by_entity)
    cross_source = [entity for entity in entities if entity["resolution_status"] == "Matched"
                    and len({key.split(":")[0] for key in entity["source_record_ids"]}) > 1]
    next_status = {entity["canonical_entity_id"]: entity["resolution_status"] for entity in entities}
    report = dict(input_counts={**counts, **nasa_counts, **{
                      f"seed_{key}": len(read(processed, key + ".csv"))
                      for key in ("failures", "lessons", "relationships", "sources")}},
                  missing_catalogs=[filename for filename, _, _ in CATALOGS.values()
                                    if not (processed / filename).is_file()],
                  entity_types=dict(sorted(Counter(entity["entity_type"] for entity in entities).items())),
                  cross_source_clusters=len(cross_source),
                  duplicate_records_resolved=len(mapping) - len(set(mapping.values())),
                  pair_decisions=dict(Counter(row["status"] for row in candidates)),
                  source_resolution=dict(Counter(entity["resolution_status"] for entity in entities
                                                if entity["resolution_status"] != "Source-supported")),
                  source_records_by_resolution=dict(Counter(
                      next_status[mapping[key]] for key in mapping)),
                  conflicts=dict(Counter(row["finding"] for row in conflicts)),
                  nasa_links=dict(sorted(Counter(row["source_record_id"].split(":")[0] + ":" +
                                                 row["link_status"] for row in links).items())),
                  nasa_records_without_link=dict(Counter(key.split(":")[0] for key in unmatched)),
                  nasa_source_review_statuses=dict(Counter(row["review_status"] for row in nasa
                                                          if row["review_status"])))
    return entities, mapping, all_obs, relationships, candidates, conflicts, report


def csv_output(path, rows, columns):
    with atomic_output(path) as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False, sort_keys=True)
                             if isinstance(value, (dict, list)) else value for key, value in row.items()})


def run(processed, evaluation, output, reports, aliases=None):
    entities, mapping, obs, relationships, candidates, conflicts, report = integrate(processed, evaluation, aliases)
    dataset = {
        "canonical_entities.csv": (entities, list(entities[0])),
        "entity_source_mapping.csv": ([dict(source_record_id=key, canonical_entity_id=value)
                                       for key, value in sorted(mapping.items())],
                                      ["source_record_id", "canonical_entity_id"]),
        "entity_relationship_candidates.csv": (relationships,
            ["subject_id", "source_record_id", "canonical_entity_id", "relationship_type", "matching_method",
             "evidence_reference", "link_status", "decision_rationale", "source_review_status"]),
    }
    diagnostics = {
        "entity_resolution_candidates.csv": (candidates, ["left_source_record_id", "right_source_record_id",
            "matching_method", "support", "conflicts", "score", "status", "rationale"]),
        "entity_conflicts.csv": (conflicts, ["canonical_entity_id", "field", "finding", "left", "right"]),
    }
    for directory, files in ((output, dataset), (reports, diagnostics)):
        directory.mkdir(parents=True, exist_ok=True)
        for filename, (rows, columns) in files.items():
            csv_output(directory / filename, rows, columns)
    with atomic_output(output / "entity_observations.jsonl") as stream:
        for rows in obs.values():
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    report["output_counts"] = {filename: len(rows) for filename, (rows, _) in
                               (dataset | diagnostics).items()}
    report["output_counts"]["entity_observations.jsonl"] = sum(map(len, obs.values()))
    write_json(reports / "entity_resolution_report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--review-dir", type=Path, default=ROOT / "data/evaluation")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "data/evaluation")
    parser.add_argument("--aliases", type=Path, help="JSON array of evidence-backed alias pairs")
    args = parser.parse_args()
    aliases = {}
    if args.aliases:
        for row in json.loads(args.aliases.read_text(encoding="utf-8-sig")):
            if len(row["names"]) != 2 or not row["source"]:
                parser.error("Each alias entry requires two names and an evidence source")
            aliases[frozenset(map(norm.name, row["names"]))] = row["source"]
    report = run(args.input_dir, args.review_dir, args.output_dir, args.report_dir, aliases)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
