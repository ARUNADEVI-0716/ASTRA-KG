"""Evidence-grounded failure pattern discovery over documented graph records."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from time import perf_counter

from knowledge_graph.query_models import GraphEdge, GraphNode, QueryResponse, QueryMetadata
from knowledge_graph.query_policy import TRUSTED_PARTITION
from pipeline.integration.graph_schema import stable_id

LIMITATIONS = (
    "Patterns are derived groupings of documented facts.",
    "A shared subsystem does not establish a shared cause.",
    "Scores describe relevance in this snapshot. They provide no failure probability or risk estimate.",
)
EVIDENCE_LEVELS = {"direct_evidence": 1.0, "indirect_provenance": 0.5, "missing": 0.0}


@dataclass(frozen=True)
class FailureCase:
    mission: GraphNode
    failure: GraphNode
    relationship: GraphEdge
    subsystems: tuple
    causes: tuple
    lessons: tuple
    outcome: tuple | None
    citations: tuple
    evidence_coverage: str
    conflicts: tuple
    support_edges: tuple = ()
    missing_references: tuple = ()
    truncated: bool = False
    associated_mission_ids: tuple = ()

    @property
    def canonical_mission_id(self):
        ids = self.mission_instance_ids
        return next(iter(ids)) if len(ids) == 1 else None

    @property
    def mission_instance_ids(self):
        direct = (self.mission.canonical_entity_id,) if self.mission.entity_type == "Mission" else ()
        return set(self.associated_mission_ids) | {key for key in direct if key}

    @property
    def missing_fields(self):
        return tuple(field for field, absent in (
            ("documented_cause", not self.causes), ("affected_subsystem", not self.subsystems),
            ("reported_mission_outcome", not self.outcome),
            ("direct_evidence_excerpt", self.evidence_coverage != "direct_evidence"),
            ("source_provenance", self.evidence_coverage == "missing"),
        ) if absent)


def _documented(case):
    edge = case.relationship
    return (edge.partition == TRUSTED_PARTITION and edge.relationship_type == "EXPERIENCED_FAILURE"
            and case.failure.entity_type == "FailureEvent"
            and case.mission.entity_type in {"Mission", "Lander", "Orbiter", "Rover", "Spacecraft"}
            and edge.source_node_id == case.mission.node_id and edge.target_node_id == case.failure.node_id
            and (edge.source_record_ids or edge.evidence_ids or case.failure.source_ids))


def documented_cases(cases):
    selected = {}
    for case in sorted(cases, key=lambda item: (item.mission.node_id, item.failure.node_id,
                                                item.relationship.edge_id)):
        if _documented(case):
            selected.setdefault((case.mission.node_id, case.failure.node_id), case)
    return list(selected.values())


def shared_nodes(cases, field):
    label = "Subsystem" if field == "subsystems" else "FailureCause"
    indexes = [{node.node_id: node for node in getattr(case, field) if node.entity_type == label}
               for case in cases]
    ids = set.intersection(*(set(index) for index in indexes))
    return [indexes[0][key] for key in sorted(ids)]


def independent_cases(cases):
    by_event = defaultdict(list)
    for case in documented_cases(cases):
        by_event[case.failure.node_id].append(case)
    selected = []
    for group in by_event.values():
        identities = set().union(*(case.mission_instance_ids for case in group))
        if len(identities) == 1:
            eligible = [case for case in group if case.canonical_mission_id]
            selected.append(min(eligible, key=lambda case: (case.mission.entity_type == "Mission",
                                                            case.mission.node_id)))
    return selected


def explain_cases(cases):
    eligible = independent_cases(cases)
    missions = {case.canonical_mission_id for case in eligible}
    failures = {case.failure.node_id for case in cases}
    subsystems, causes = shared_nodes(cases, "subsystems"), shared_nodes(cases, "causes")
    return {"distinct_canonical_missions": len(missions), "distinct_failure_events": len(failures),
            "shared_subsystems": subsystems, "shared_documented_causes": causes,
            "eligible_cross_mission_support": len(missions) >= 2 and len(failures) >= 2
                                               and len(eligible) == len(failures)
                                               and bool(subsystems or causes),
            "differences": [{"entity_id": case.mission.node_id, "entity_type": case.mission.entity_type,
                             "failure_id": case.failure.node_id, "documented_causes": case.causes,
                             "reported_outcome": case.outcome, "missing_fields": case.missing_fields,
                             "unresolved_conflicts": case.conflicts} for case in cases]}


def rank_patterns(cases):
    buckets = defaultdict(list)
    identities = {}
    for case in independent_cases(cases):
        for field, kind in (("subsystems", "shared_subsystem"), ("causes", "shared_documented_cause")):
            label = "Subsystem" if field == "subsystems" else "FailureCause"
            for node in {node.node_id: node for node in getattr(case, field)
                         if node.entity_type == label}.values():
                key = (kind, node.node_id)
                identities[key] = node
                buckets[key].append(case)

    patterns = []
    for (kind, key), group in sorted(buckets.items()):
        support = {case.canonical_mission_id for case in group}
        if len(support) < 2:
            continue
        count = len(group)
        summary = explain_cases(group)
        components = {
            "shared_subsystem": 25 if summary["shared_subsystems"] else 0,
            "shared_documented_cause": 25 if summary["shared_documented_causes"] else 0,
            "distinct_missions": round(20 * min(len(support) / 3, 1), 2),
            "evidence_availability": round(20 * sum(EVIDENCE_LEVELS[c.evidence_coverage]
                                                   for c in group) / count, 2),
            "derived_lesson_availability": round(10 * sum(bool(c.lessons) for c in group) / count, 2),
        }
        identity = identities[kind, key]
        patterns.append({"pattern_id": stable_id("pattern", kind, key),
                         "name": f"{'Subsystem' if kind == 'shared_subsystem' else 'Documented cause'}: {identity.name}",
                         "type": kind, "classification": "derived_pattern_interpretation",
                         "shared_entity": identity, "mission_ids": sorted(support),
                         "distinct_mission_support_count": len(support), "cases": group,
                         "similarities_and_differences": summary, "score": round(sum(components.values()), 2),
                         "score_components": components, "limitations": LIMITATIONS,
                         "insufficient_evidence_for_shared_cause": not bool(summary["shared_documented_causes"]),
                         "evidence_coverage": dict(sorted(Counter(c.evidence_coverage for c in group).items())),
                         "unresolved_conflict_count": len({item["finding_id"] for c in group for item in c.conflicts})})
    return sorted(patterns, key=lambda row: (-row["score"], row["unresolved_conflict_count"], row["pattern_id"]))


class FailurePatternService:
    def __init__(self, queries):
        self.queries = queries

    def cases(self, *, subsystem=None, entity=None):
        started = perf_counter()
        result = self.queries.failures(entity, subsystem=subsystem, limit=50, include_derived=True)
        if result.status != "ok":
            return result, []
        lessons = defaultdict(dict)
        for item in result.data.get("derived_opt_in", []):
            relationship, lesson = item["relationship"], item["lesson"]
            if (relationship.partition == "derived" and relationship.relationship_type == "HAS_LESSON"
                    and lesson.entity_type == "EngineeringLesson"
                    and relationship.source_node_id == item["failure_id"]
                    and relationship.target_node_id == lesson.node_id):
                lessons[item["failure_id"]][lesson.node_id] = {
                    "lesson": lesson, "relationship": relationship, "classification": "derived_lesson"}
        cases = []
        evidence_cache, profile_cache = {}, {}
        for row in result.data["documented"]:
            mission, failure, edge = row["mission"], row["failure"], row["relationship"]
            if not _documented(FailureCase(mission, failure, edge, (), (), (), None, (), "missing", ())):
                continue
            supports = defaultdict(dict)
            support_edges = []
            for item in row["related"]:
                node, rel = item["entity"], item["relationship"]
                expected = {"AFFECTS_SUBSYSTEM": "Subsystem", "CAUSED_BY": "FailureCause"}.get(rel.relationship_type)
                if (node.entity_type == expected and rel.partition == TRUSTED_PARTITION
                        and rel.source_node_id == failure.node_id and rel.target_node_id == node.node_id
                        and (rel.source_record_ids or rel.evidence_ids or node.source_ids)):
                    supports[expected][node.node_id] = node
                    support_edges.append(rel)
            if mission.node_id not in profile_cache:
                profile_cache[mission.node_id] = self.queries.profile(mission.node_id)
            profile = profile_cache[mission.node_id]
            outcome = profile.data.get("observed_values", {}).get("mission_outcome")
            associated = set()
            if profile.status == "ok" and not profile.metadata.truncated:
                for association in profile.data.get("related", []):
                    target, link = association["entity"], association["relationship"]
                    if (target.entity_type == "Mission" and target.canonical_entity_id
                            and link.relationship_type == "PART_OF" and link.partition == TRUSTED_PARTITION
                            and link.verification_status == "confirmed" and link.source_record_ids
                            and link.source_node_id == mission.node_id and link.target_node_id == target.node_id):
                        associated.add(target.canonical_entity_id)
            links = [edge, *sorted(support_edges, key=lambda link: link.edge_id)]
            keys = [("node", failure.node_id), *(("relationship", link.edge_id) for link in links)]
            coverage, citations, missing_references, conflicts = [], [], [], {}
            clipped = result.metadata.truncated or profile.metadata.truncated
            for kind, identifier in [*keys, ("node", mission.node_id)]:
                if (kind, identifier) not in evidence_cache:
                    evidence_cache[kind, identifier] = self.queries.conflicts(identifier, kind=kind)
                checked = evidence_cache[kind, identifier]
                for finding in checked.data.get("unresolved_findings", []):
                    conflicts[finding["finding_id"]] = finding
                clipped |= checked.metadata.truncated
            for kind, identifier in keys:
                proof = self.queries.evidence(identifier, kind=kind)
                coverage.append(proof.data.get("coverage", {}).get("classification", "missing"))
                citations.extend({"support_kind": kind, "support_id": identifier, "citation": citation}
                                 for citation in proof.data.get("citations", []))
                missing_references.extend(proof.data.get("missing_references", []))
                clipped |= proof.metadata.truncated
            cases.append(FailureCase(mission, failure, edge,
                                     tuple(supports["Subsystem"][key] for key in sorted(supports["Subsystem"])),
                                     tuple(supports["FailureCause"][key] for key in sorted(supports["FailureCause"])),
                                     tuple(lessons[failure.node_id][key] for key in sorted(lessons[failure.node_id])),
                                     tuple(outcome) if outcome else None, tuple(citations),
                                     max(coverage, key=EVIDENCE_LEVELS.__getitem__), tuple(conflicts.values()),
                                     tuple(support_edges), tuple(missing_references), clipped, tuple(sorted(associated))))
        return QueryResponse(result.status, result.data, QueryMetadata(
            round((perf_counter() - started) * 1000, 3), result.metadata.policy,
            result.metadata.truncated)), documented_cases(cases)

    def _response(self, result, status, data, cases=()):
        clipped = result.metadata.truncated or any(case.truncated for case in cases)
        return QueryResponse(status, data, QueryMetadata(result.metadata.elapsed_ms,
                             policy="trusted_facts+explicit_derived_lesson_audit", truncated=clipped))

    def discover(self, *, subsystem=None):
        result, cases = self.cases(subsystem=subsystem)
        if result.status != "ok":
            return result
        patterns = rank_patterns(cases)
        status = "ok" if patterns else "incomplete" if result.metadata.truncated else "insufficient_evidence"
        return self._response(result, status, {"patterns": patterns, "documented_failure_count": len(cases),
                              "limitations": LIMITATIONS}, cases)

    def related(self, entity):
        selection = self.queries.profile(entity)
        if selection.status != "ok":
            return selection
        result, cases = self.cases()
        if result.status != "ok":
            return result
        identifier = selection.data["entity"].node_id
        own = [case for case in cases if case.mission.node_id == identifier]
        if not own:
            return self._response(result, "incomplete" if result.metadata.truncated else "insufficient_evidence",
                                  {"documented_failures": [], "related_failures": [], "limitations": LIMITATIONS})
        related = []
        for other in cases:
            if other.mission.node_id == identifier:
                continue
            for case in own:
                explanation = explain_cases([case, other])
                if explanation["shared_subsystems"] or explanation["shared_documented_causes"]:
                    related.append({"failure": other, "compared_with": case.failure.node_id,
                                    "explanation": explanation})
        return self._response(result, "ok", {"documented_failures": own, "related_failures": related,
                              "limitations": LIMITATIONS}, cases)

    def pattern(self, pattern_id):
        result = self.discover()
        if result.status not in {"ok", "insufficient_evidence"}:
            return result
        patterns = [pattern for pattern in result.data["patterns"] if pattern["pattern_id"] == pattern_id]
        return QueryResponse("ok" if patterns else "not_found",
                             {"patterns": patterns, "limitations": LIMITATIONS}, result.metadata)

    def explain(self, first, second):
        if first == second:
            raise ValueError("Provide two distinct failure IDs.")
        result, cases = self.cases()
        if result.status != "ok":
            return result
        by_id = defaultdict(list)
        for case in cases:
            by_id[case.failure.node_id].append(case)
        if len(by_id[first]) > 1 or len(by_id[second]) > 1:
            return self._response(result, "ambiguous", {"matches": [*by_id[first], *by_id[second]]})
        if not by_id[first] or not by_id[second]:
            return self._response(result, "incomplete" if result.metadata.truncated else "not_found",
                                  {"missing_failure_ids": [key for key in (first, second) if not by_id[key]]})
        pair = [by_id[first][0], by_id[second][0]]
        explanation = explain_cases(pair)
        return self._response(result, "ok" if explanation["eligible_cross_mission_support"] else "insufficient_evidence",
                              {"cases": pair, "explanation": explanation, "limitations": LIMITATIONS}, pair)
