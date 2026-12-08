"""Read-only M5 intelligence over existing query, evidence and trust policies."""

from itertools import combinations, product
from time import perf_counter

from knowledge_graph.query_models import QueryMetadata, QueryResponse
from knowledge_graph.query_policy import TRUSTED_PARTITION

from .failure_patterns import FailurePatternService
from .mission_dates import DATE_FIELDS, compare_dates, date_interval, ambiguous_date


MISSION_TYPES = {"Mission", "Lander", "Orbiter", "Spacecraft", "Rover"}
TECHNOLOGY_LINKS = {"LAUNCHED_BY": "LaunchVehicle", "CARRIES": "Instrument",
                    "HAS_SPACECRAFT_OBSERVATION": "Spacecraft"}
UNCERTAIN_IDENTITY = {"unresolved", "ambiguous", "conflicting"}
CANDIDATE_STATES = {"pending_review", "candidate_unverified", "unverified", "needs_more_evidence", "rejected"}


def _finish(feature, started, subject, items, gaps=(), *, status=None, truncated=False, **context):
    if not items and not gaps and status is None and not truncated:
        gaps = ("No supported records matched the request.",)
    return QueryResponse(status or ("incomplete" if truncated else "ok" if items else "insufficient_evidence"),
                         {"feature": feature, "subject": subject, "items": items,
                          "gaps": list(gaps), **context},
                         QueryMetadata(round((perf_counter() - started) * 1000, 3),
                                       policy="factual_with_separate_review_and_hypotheses", truncated=truncated))


def _unresolved(feature, started, subject, response):
    return _finish(feature, started, subject, [], status=response.status,
                   truncated=response.metadata.truncated, resolution=response.data)


def _edge_is(edge, kind, source, target, partition=TRUSTED_PARTITION):
    return (edge.partition == partition and edge.relationship_type == kind
            and (edge.source_node_id, edge.target_node_id) == (source, target)
            and bool(edge.source_record_ids or edge.evidence_ids))


def _technology(profile):
    subject = profile["entity"].node_id
    return {(link.relationship_type, node.node_id): item
            for item in profile["related"]
            for link, node in [(item["relationship"], item["entity"])]
            if TECHNOLOGY_LINKS.get(link.relationship_type) == node.entity_type
            and _edge_is(link, link.relationship_type, subject, node.node_id)}


def _observations(profile, field):
    return [
        {"value": value, "scope": observation.get("scope"), "observation_id": observation["observation_id"],
         "source_record_id": observation.get("source_record_id"),
         "source_date_text": observation.get("source_date_text"),
         "retrieved_at": observation.get("retrieved_at"),
         "url": observation.get("url") or next(iter(observation.get("source_urls", [])), None)}
        for observation in profile["source_observations"] for value in observation["values"].get(field, [])
    ]


class MissionIntelligence:
    def __init__(self, queries):
        self.queries = queries
        self.failures = FailurePatternService(queries)

    def _proof(self, kind, identifier):
        response = self.queries.evidence(identifier, kind=kind)
        return {"identifier": identifier, "kind": kind, "status": response.status,
                "truncated": response.metadata.truncated, **response.data}

    def advise(self, entity, *, limit=8):
        """Rank documented case relevance with transparent mission comparison signals."""
        started = perf_counter()
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Advisor limit must be between 1 and 20.")
        target = self.queries.profile(entity)
        if target.status != "ok":
            return _unresolved("advisor", started, entity, target)
        mission = target.data["entity"]
        if mission.entity_type not in MISSION_TYPES:
            return _finish("advisor", started, mission, [], ["A mission or mission component is required."])
        response, cases = self.failures.cases()
        if response.status != "ok":
            return _unresolved("advisor", started, mission, response)
        own = [case for case in cases if mission.node_id in {case.mission.node_id, case.canonical_mission_id}]
        subsystems = {sub.node_id for case in own for sub in case.subsystems}
        classifications = {row["value"].casefold().strip() for row in _observations(target.data, "classification")
                           if row["url"]}
        vehicle_links = {key: row for key, row in _technology(target.data).items() if key[0] == "LAUNCHED_BY"}
        truncated = target.metadata.truncated or response.metadata.truncated or any(case.truncated for case in cases)
        profiles = {mission.node_id: target}
        ranked = {}
        for case in cases:
            key = case.mission.node_id
            if key not in profiles:
                profiles[key] = self.queries.profile(key)
            other = profiles[key]
            truncated |= other.metadata.truncated
            signals = []
            if case in own:
                signals.append({"reason": "documented_mission_history", "points": 45})
            shared_subsystems = subsystems & {sub.node_id for sub in case.subsystems}
            if shared_subsystems:
                edges = {edge.edge_id: edge for record in [*own, case] for edge in record.support_edges
                         if edge.relationship_type == "AFFECTS_SUBSYSTEM"
                         and edge.target_node_id in shared_subsystems}
                reason = "documented_subsystem_context" if case in own else "shared_documented_failure_subsystem"
                signals.append({"reason": reason, "points": 30, "graph_edges": list(edges.values())})
            if other.status == "ok" and case not in own:
                links = _technology(other.data)
                shared_vehicles = vehicle_links.keys() & links.keys()
                if shared_vehicles:
                    signals.append({"reason": "same_documented_launch_vehicle", "points": 15,
                                    "graph_edges": [campaign[identity]["relationship"]
                                                    for identity in sorted(shared_vehicles)
                                                    for campaign in (vehicle_links, links)]})
                overlap = [row for row in _observations(other.data, "classification") if row["url"]
                           and row["value"].casefold().strip() in classifications]
                if overlap:
                    observations = [row for row in _observations(target.data, "classification") if row["url"]
                                    and row["value"].casefold().strip() in
                                    {value["value"].casefold().strip() for value in overlap}]
                    signals.append({"reason": "shared_source_classification", "points": 10,
                                    "source_observations": [*observations, *overlap]})
            if not signals:
                continue
            score = sum(signal["points"] for signal in signals)
            previous = ranked.get(case.failure.node_id)
            if previous is None or score > previous["relevance_score"]:
                ranked[case.failure.node_id] = {
                    "classification": "derived_advice", "relevance_score": score, "reasons": signals,
                    "documented_case": case, "derived_lessons": case.lessons, "citations": case.citations,
                }
        items = sorted(ranked.values(), key=lambda row: (-row["relevance_score"],
                                                        row["documented_case"].failure.node_id))
        for item in items[:limit]:
            for reason in item["reasons"]:
                reason["evidence"] = [self._proof("relationship", edge.edge_id)
                                      for edge in reason.get("graph_edges", [])]
                truncated |= any(proof["truncated"] for proof in reason["evidence"])
        gaps = [] if items else ["No documented historical case matched the available mission characteristics."]
        if not subsystems:
            gaps.append("The selected mission has no documented failure-subsystem links in the inspected cases.")
        return _finish("advisor", started, mission, items[:limit], gaps, truncated=truncated or len(items) > limit,
                       score_meaning="Relevance points only. They do not estimate failure likelihood or severity.")

    def checklist(self, entity, *, limit=8):
        """Turn only stored, attributed verification activities into reviewable checks."""
        started = perf_counter()
        advice = self.advise(entity, limit=limit)
        mission = advice.data["subject"]
        if advice.status not in {"ok", "incomplete", "insufficient_evidence"}:
            return _unresolved("checklist", started, mission, advice)
        lessons = {}
        for item in advice.data["items"]:
            case = item["documented_case"]
            for lesson in item["derived_lessons"]:
                node, edge = lesson["lesson"], lesson["relationship"]
                if _edge_is(edge, "HAS_LESSON", case.failure.node_id, node.node_id, "derived"):
                    lessons.setdefault(node.node_id, []).append((node, edge, case))
        if not lessons:
            return _finish("checklist", started, mission, [], ["No attributed historical lessons qualified."],
                           truncated=advice.metadata.truncated)
        tasks = self.queries.verification_tasks(sorted(lessons))
        truncated = advice.metadata.truncated or tasks.metadata.truncated
        items = []
        for row in tasks.data.get("derived_opt_in", []):
            identifier, task, edge = row["lesson_id"], row["task"], row["relationship"]
            if (identifier not in lessons or task.entity_type != "VerificationActivity"
                    or not _edge_is(edge, "REQUIRES_VERIFICATION", identifier, task.node_id, "derived")):
                continue
            proof = self._proof("relationship", edge.edge_id)
            truncated |= proof["truncated"]
            if not proof.get("citations"):
                continue
            histories = lessons[identifier]
            items.append({"classification": "derived_verification_draft", "action": task.name,
                          "task": task, "lesson": histories[0][0], "task_relationship": edge,
                          "historical_support": [{"failure_id": case.failure.node_id, "lesson_relationship": link,
                                                  "citations": case.citations} for _, link, case in histories],
                          "evidence_to_record": "Retain the test or review procedure, results, and reviewer disposition.",
                          "acceptance_criteria": None, "review_required": True, "citations": proof["citations"]})
        return _finish("checklist", started, mission, items[:limit],
                       ["Mission-specific acceptance criteria require engineering review."] if items else
                       ["No source-attributed verification activity was available."],
                       truncated=truncated or len(items) > limit)

    def temporal(self, entity):
        started = perf_counter()
        response = self.queries.profile(entity)
        if response.status != "ok":
            return _unresolved("temporal", started, entity, response)
        mission = response.data["entity"]
        findings = self.queries.conflicts(mission.node_id)
        dates = {field: _observations(response.data, field) for field in DATE_FIELDS}
        uncertain = (not mission.canonical_entity_id
                     or (mission.resolution_status or "").casefold() in UNCERTAIN_IDENTITY)
        flags = {}
        for finding in findings.data.get("unresolved_findings", []):
            if finding["field"] not in DATE_FIELDS:
                continue
            refs = [side["stored_reference"] for side in finding["sides"]]
            key = (finding["field"], frozenset((ref["observation_id"], ref["value"]) for ref in refs))
            flags[key] = finding
        comparisons = []
        pairings = [(field, combinations(rows, 2)) for field, rows in dates.items()]
        pairings.append(("planned_vs_actual_launch", product(dates["planned_launch_date"], dates["launch_date"])))
        for field, pairs in pairings:
            for left, right in pairs:
                key = (field, frozenset((row["observation_id"], row["value"]) for row in (left, right)))
                finding = flags.get(key)
                classification = compare_dates(field, left, right, identity_uncertain=uncertain)
                if finding and finding["category"] == "ambiguous_format":
                    classification = "ambiguous_date_format"
                if classification == "consistent":
                    continue
                comparisons.append({"classification": classification, "field": field, "observations": [left, right],
                                    "stored_finding_id": finding["finding_id"] if finding else None,
                                    "citations": [row for row in (left, right) if row["url"]],
                                    "review_required": classification not in
                                    {"compatible_precision", "different_event_scope"}})
                if len(comparisons) > 24:
                    break
            if len(comparisons) > 24:
                break
        gaps = [] if comparisons else ["No differing comparable date observations were found in the bounded profile."]
        return _finish("temporal", started, mission, comparisons[:24], gaps,
                       truncated=response.metadata.truncated or findings.metadata.truncated or len(comparisons) > 24,
                       unresolved_findings=findings.data.get("unresolved_findings", []), date_observations=dates)

    def technology(self, entities):
        started = perf_counter()
        if isinstance(entities, str):
            raise ValueError("Provide two to five mission identifiers.")
        entities = tuple(entities)
        if not 2 <= len(entities) <= 5:
            raise ValueError("Provide two to five mission identifiers.")
        records, missions, truncated = [], [], False
        for entity in entities:
            response = self.queries.profile(entity)
            if response.status != "ok":
                return _unresolved("technology", started, entity, response)
            mission = response.data["entity"]
            if mission.entity_type not in MISSION_TYPES or mission.node_id in {node.node_id for node in missions}:
                raise ValueError("Technology comparison requires distinct missions or mission components.")
            missions.append(mission)
            launches = _observations(response.data, "launch_date")
            intervals = [date_interval(row["value"]) if not ambiguous_date(row.get("source_date_text"))
                         else None for row in launches]
            bounds = None
            if intervals and all(intervals) and not response.metadata.truncated:
                earliest = max(interval[0] for interval in intervals)
                latest = min(interval[1] for interval in intervals)
                if earliest <= latest:
                    bounds = (earliest.isoformat(), latest.isoformat())
            records.append((mission, launches, bounds, _technology(response.data)))
            truncated |= response.metadata.truncated

        items = []
        identities = sorted(set().union(*(set(record[3]) for record in records)))
        for kind, key in identities[:24]:
            uses = []
            for mission, dates, bounds, links in records:
                if (kind, key) not in links:
                    continue
                link = links[kind, key]
                evidence = self._proof("relationship", link["relationship"].edge_id)
                truncated |= evidence["truncated"]
                uses.append({"mission": mission, "actual_launch_observations": dates,
                             "compatible_launch_interval": bounds, "relationship": link["relationship"],
                             "technology": link["entity"], "evidence": evidence})
            ordered_pairs = [(left["mission"].node_id, right["mission"].node_id) for left, right in product(uses, repeat=2)
                             if left["compatible_launch_interval"] and right["compatible_launch_interval"]
                             and left["compatible_launch_interval"][1] < right["compatible_launch_interval"][0]]
            items.append({"classification": "documented_technology_comparison", "relationship_type": kind,
                          "technology_id": key, "observed_uses": uses, "earlier_launch_pairs": ordered_pairs,
                          "citations": [citation for use in uses for citation in use["evidence"].get("citations", [])]})
        chronology = [{"mission": mission, "launch_observations": dates, "compatible_launch_interval": bounds}
                      for mission, dates, bounds, _ in sorted(records, key=lambda record:
                          (record[2] is None, record[2] or (), record[0].node_id))]
        return _finish("technology", started, missions, items,
                       ["Technology links are sparse. Unlinked technology remains unknown."],
                       truncated=truncated or len(identities) > 24,
                       mission_chronology=chronology,
                       chronology_meaning="Launch chronology records observed use only. Lineage requires separate evidence.")

    def impact(self, subsystem, *, scenario="degradation"):
        started = perf_counter()
        if scenario not in {"degradation", "unavailability"}:
            raise ValueError("Choose degradation or unavailability.")
        response, cases = self.failures.cases(subsystem=subsystem)
        if response.status != "ok":
            return _unresolved("impact", started, subsystem, response)
        items = []
        for case in cases:
            for edge in case.support_edges:
                if edge.relationship_type != "AFFECTS_SUBSYSTEM":
                    continue
                for node in case.subsystems:
                    if node.node_id != edge.target_node_id or subsystem.casefold().strip() not in {
                            node.node_id.casefold(), node.name.casefold()}:
                        continue
                    items.append({"classification": "hypothetical_impact", "scenario": scenario,
                                  "documented_trace": {"affected_subsystem": node, "historical_case": case,
                                                       "relationships": [case.relationship, edge]},
                                  "potential_impact": f"If {node.name} experiences {scenario}, review whether "
                                                      f"the function involved in {case.failure.name} could be affected. "
                                                      f"Use the {case.mission.name} case as historical context.",
                                  "citations": case.citations, "propagation_established": False})
        return _finish("impact", started, subsystem, items,
                       ["Historical associations identify review targets. The graph has no validated propagation model."],
                       truncated=response.metadata.truncated or any(case.truncated for case in cases))

    def uncertainty(self, identifier, *, kind="node"):
        started = perf_counter()
        proof = self._proof(kind, identifier)
        if proof["status"] != "ok":
            return _finish("uncertainty", started, identifier, [], status=proof["status"],
                           truncated=proof["truncated"], resolution=proof)
        audit = self.queries.conflicts(identifier, kind=kind)
        target = proof["target"]
        partition = getattr(target, "partition", None)
        status = target.verification_status
        if partition is None:
            partition = ("review_audit" if kind == "claim" or target.entity_type in
                         {"EngineeringClaim", "ConflictFinding"} or status in CANDIDATE_STATES else
                         "derived" if target.entity_type in {"EngineeringLesson", "Recommendation",
                                                             "VerificationActivity"} else "graph_record")
        coverage = proof["coverage"]
        conflicts = audit.data.get("unresolved_findings", [])
        gaps = []
        if coverage["classification"] != "direct_evidence":
            gaps.append("No direct supporting span was returned.")
        if conflicts:
            gaps.append("Unresolved source findings require review.")
        if partition in {"candidate", "derived", "review_audit"}:
            gaps.append("Verification or review status constrains use of this record.")
        if proof.get("missing_references"):
            gaps.append("Some stored provenance references could not be resolved.")
        item = {"classification": "evidence_audit", "knowledge_partition": partition,
                "verification_status": status, "coverage": coverage, "citations": proof["citations"],
                "missing_references": proof["missing_references"], "unresolved_findings": conflicts,
                "unavailable_citation_fields": sorted({field for citation in proof["citations"]
                                                       for field in citation.unavailable_fields})}
        clipped = proof["truncated"] or audit.metadata.truncated
        return _finish("uncertainty", started, target, [item], gaps, truncated=clipped,
                       status="insufficient_evidence" if not clipped and coverage["classification"] == "missing" else None,
                       coverage_meaning="Coverage measures retrievable support, without estimating factual confidence.")
