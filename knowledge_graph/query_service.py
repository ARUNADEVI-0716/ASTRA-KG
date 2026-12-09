"""Read-only ASTRA-KG API. Call named operations with data parameters."""

from collections import defaultdict
import json
from time import perf_counter

from . import entity_queries as cypher
from . import traversal
from .evidence import EvidenceReader
from .query_models import GraphEdge, GraphNode, QueryMetadata, QueryResponse
from pipeline.integration.graph_schema import load_schema

SEARCH_MODES = ("id", "exact", "insensitive", "partial", "alias")
RELATED = ("PARTICIPATED_IN", "LAUNCHED_BY", "ASSOCIATED_WITH_LAUNCH",
           "HAS_SPACECRAFT_OBSERVATION", "PART_OF", "FOLLOWS_ON_FROM", "CARRIES")
OBSERVATION_FIELDS = ("classification", "launch_date", "mission_end_date", "planned_launch_date",
                      "mission_outcome", "mission_status", "objectives")


def _bounded(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer between {low} and {high}.")
    return value


def _term(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
        raise ValueError("Enter a nonempty search or identifier of at most 160 characters.")
    return value.strip()


class QueryService:
    def __init__(self, connection, *, timeout=5, schema=None):
        self._connection = connection
        self._timeout = _bounded(timeout, "Timeout", 1, 30)
        self._schema = schema if schema is not None else load_schema()

    def _run(self, operation, *, policy=None):
        from neo4j import unit_of_work

        started = perf_counter()
        status, data, truncated = self._connection.execute_read(unit_of_work(timeout=self._timeout)(operation))
        policy = policy or ("trusted_factual+derived_opt_in" if "derived_opt_in" in data else "trusted_factual")
        return QueryResponse(status, data, QueryMetadata(round((perf_counter() - started) * 1000, 3),
                                                         policy=policy, truncated=truncated))

    def _allow(self, values, field):
        if isinstance(values, str) or any(value not in self._schema[field] for value in values):
            raise ValueError(f"Unsupported graph filter in {field}.")
        return tuple(sorted(set(values)))

    def _options(self, depth, limit, direction, types, labels):
        _bounded(depth, "Depth", 1, 3)
        _bounded(limit, "Limit", 1, 100)
        if direction not in cypher.DIRECTIONS:
            raise ValueError("Direction must be incoming, outgoing, or both.")
        return self._allow(types, "relationships"), self._allow(labels, "node_labels")

    def _matches(self, tx, term, mode, label, limit):
        found = {}
        truncated = False
        if mode != "alias":
            query = cypher.BY_ID if mode == "id" else cypher.BY_NAME
            rows = tx.run(query, term=term, mode=mode, label=label, cap=limit + 1).data()
            truncated = len(rows) > limit
            for row in rows:
                node = GraphNode.from_props(row["node"])
                normalized = node.name.lower()
                rank = (0 if node.name == term or mode == "id" else 1 if normalized == term.lower()
                        else 3 if normalized.startswith(term.lower()) else 4)
                found[node.node_id] = (rank, node)
        if mode in {"partial", "alias"}:
            rows = tx.run(cypher.WITH_ALIASES, label=label, cap=129).data()
            truncated |= len(rows) > 128
            for row in rows[:128]:
                node = GraphNode.from_props(row["node"])
                if any(alias.lower() == term.lower() for alias in node.aliases):
                    prior = found.get(node.node_id, (2, node))
                    found[node.node_id] = min(prior[0], 2), node
        ranked = sorted(found.values(), key=lambda item: (item[0], item[1].name.lower(), item[1].node_id))
        return [node for _, node in ranked[:limit]], truncated or len(ranked) > limit

    def search(self, term, *, mode="partial", entity_type=None, limit=20):
        term = _term(term)
        _bounded(limit, "Limit", 1, 100)
        if mode not in SEARCH_MODES:
            raise ValueError("Unsupported search mode.")
        if entity_type is not None:
            self._allow((entity_type,), "node_labels")

        def read(tx):
            matches, clipped = self._matches(tx, term, mode, entity_type, limit)
            ambiguous = len(matches) > 1 or bool(matches and clipped)
            status = "ambiguous" if ambiguous else "ok" if matches else "incomplete" if clipped else "not_found"
            return status, {"matches": matches, "ambiguous": ambiguous}, clipped

        return self._run(read)

    def entity_catalog(self):
        """List canonical entities for bounded lexical mention resolution."""
        def read(tx):
            rows = tx.run(cypher.ENTITY_CATALOG, cap=401).data()
            return "ok", {"matches": [GraphNode.from_props(row["node"]) for row in rows[:400]]}, len(rows) > 400

        return self._run(read)

    def _resolve(self, tx, term, label=None):
        mode = "id" if term.startswith(("astra-", "demo-")) else "insensitive"
        if mode == "insensitive":
            exact, clipped = self._matches(tx, term, mode, label, 20)
            aliases, alias_clipped = self._matches(tx, term, "alias", label, 20)
            combined = {node.node_id: node for node in (*exact, *aliases)}
            matches = sorted(combined.values(), key=lambda node: (node.name.lower(), node.node_id))[:20]
            clipped |= alias_clipped or len(combined) > 20
        else:
            matches, clipped = self._matches(tx, term, mode, label, 20)
        if len(matches) != 1 or clipped:
            status = "ambiguous" if len(matches) > 1 else "incomplete" if clipped else "not_found"
            return None, (status, {"matches": matches}, clipped)
        return matches[0], None

    def _profile(self, tx, node):
        groups, clipped = traversal.adjacency(tx, [node.node_id], "both", RELATED)
        related, observations = [], []
        for neighbor, edge in groups.get(node.node_id, ()):
            related.append({"entity": neighbor, "relationship": edge})
        # Read observation payloads through factual HAS_OBSERVATION edges only.
        rows = tx.run(cypher.OBSERVATIONS, id=node.node_id, cap=65).data()
        values = defaultdict(set)
        for row in rows[:64]:
            obs = json.loads(row["payload"])["observation"]
            fields = {key: obs.get("values", {}).get(key, []) for key in OBSERVATION_FIELDS}
            original = obs.get("original", {})
            for key in ("mission_objectives", "objectives"):
                text = original.get(key)
                if isinstance(text, str) and text.strip():
                    fields["objectives"].append(text)
            for field, options in fields.items():
                values[field].update(options)
            observations.append({"observation_id": row["id"], "source_record_id": obs["source_record_id"],
                                 "url": obs.get("url"), "source_urls": obs.get("source_urls", []),
                                 "retrieved_at": obs.get("retrieved_at"), "values": fields})
        marker = '"canonical_entity_id":' + json.dumps(node.canonical_entity_id, ensure_ascii=False)
        conflicts = tx.run(cypher.CONFLICT_COUNT, marker=marker).single()["count"]
        return {"entity": node, "related": related, "source_observations": observations,
                "observed_values": {field: sorted(values[field]) or None for field in OBSERVATION_FIELDS},
                "audit": {"unresolved_conflict_count": conflicts}}, clipped or len(rows) > 64

    def profile(self, entity):
        entity = _term(entity)

        def read(tx):
            node, error = self._resolve(tx, entity)
            if error:
                return error
            data, clipped = self._profile(tx, node)
            return "ok", data, clipped

        return self._run(read)

    def neighbours(self, entity, *, depth=1, limit=20, direction="both", relationship_types=(), node_labels=()):
        entity = _term(entity)
        types, labels = self._options(depth, limit, direction, relationship_types, node_labels)

        def read(tx):
            node, error = self._resolve(tx, entity)
            if error:
                return error
            data, clipped = traversal.neighbours(tx, node, depth, limit, direction, types, labels)
            return "ok", data, clipped

        return self._run(read)

    def path(self, start, target, *, depth=3, limit=3, direction="both", relationship_types=(),
             include_coverage=False):
        start, target = _term(start), _term(target)
        types, _ = self._options(depth, limit, direction, relationship_types, ())
        if include_coverage:
            _bounded(limit, "Path limit with coverage", 1, 5)

        def read(tx):
            source, error = self._resolve(tx, start)
            if error:
                return error[0], {**error[1], "endpoint": "start"}, error[2]
            dest, error = self._resolve(tx, target)
            if error:
                return error[0], {**error[1], "endpoint": "target"}, error[2]
            data, clipped = traversal.paths(tx, source, dest, depth, limit, direction, types)
            status = "ok" if data["paths"] else "incomplete" if clipped else "no_path"
            if include_coverage:
                reader = EvidenceReader(tx, 12)
                data["evidence_coverage"] = []
                for path in data["paths"]:
                    summary, limited = reader.path_coverage(path)
                    data["evidence_coverage"].append(summary)
                    clipped |= limited
            return status, data, clipped

        return self._run(read, policy="trusted_factual+provenance_audit" if include_coverage else None)

    def _history(self, tx, mission, subsystem, limit, include_derived):
        rows = tx.run(cypher.FAILURES, mission=mission, subsystem=subsystem, cap=limit + 1).data()
        clipped = len(rows) > limit
        ids = {row["failure"]["node_id"] for row in rows[:limit]}
        groups, limited = traversal.adjacency(tx, ids, "outgoing", ("AFFECTS_SUBSYSTEM", "CAUSED_BY")) if ids else ({}, False)
        documented = [{"mission": GraphNode.from_props(row["mission"]),
                       "failure": GraphNode.from_props(row["failure"]),
                       "relationship": GraphEdge.from_props(row["edge"]),
                       "related": [{"entity": node, "relationship": edge}
                                   for node, edge in groups.get(row["failure"]["node_id"], [])]}
                      for row in rows[:limit]]
        data = {"documented": documented}
        if include_derived:
            derived = tx.run(cypher.DERIVED_LESSONS, ids=sorted(ids), cap=limit + 1).data() if ids else []
            limited |= len(derived) > limit
            data["derived_opt_in"] = [{"failure_id": row["failure"]["node_id"],
                                       "lesson": GraphNode.from_props(row["lesson"]),
                                       "relationship": GraphEdge.from_props(row["edge"])}
                                      for row in derived[:limit]]
        return data, clipped or limited

    def failures(self, entity=None, *, subsystem=None, limit=20, include_derived=False):
        _bounded(limit, "Limit", 1, 100)
        entity = _term(entity) if entity is not None else None
        subsystem = _term(subsystem) if subsystem is not None else None
        if entity and subsystem:
            raise ValueError("Choose either a mission or a subsystem.")

        def read(tx):
            mission_id = subsystem_id = None
            if entity:
                node, error = self._resolve(tx, entity)
                if error:
                    return error
                mission_id = node.node_id
            if subsystem:
                rows = tx.run(cypher.SUBSYSTEM, term=subsystem, cap=21).data()
                if len(rows) != 1:
                    return ("ambiguous" if rows else "not_found"), {
                        "matches": [GraphNode.from_props(row["node"]) for row in rows[:20]]}, len(rows) > 20
                subsystem_id = rows[0]["node"]["node_id"]
            data, clipped = self._history(tx, mission_id, subsystem_id, limit, include_derived)
            return "ok", data, clipped

        return self._run(read)

    def verification_tasks(self, lesson_ids, *, limit=30):
        """Read explicitly opted-in derived verification tasks for known lesson IDs."""
        _bounded(limit, "Limit", 1, 100)
        if isinstance(lesson_ids, str):
            raise ValueError("Provide a sequence of lesson IDs.")
        ids = sorted({_term(key) for key in lesson_ids})
        _bounded(len(ids), "Lesson count", 1, 50)

        def read(tx):
            rows = tx.run(cypher.VERIFICATION_TASKS, ids=ids, cap=limit + 1).data()
            return "ok", {"derived_opt_in": [
                {"lesson_id": row["lesson_id"], "relationship": GraphEdge.from_props(row["edge"]),
                 "task": GraphNode.from_props(row["task"])} for row in rows[:limit]
            ]}, len(rows) > limit

        return self._run(read, policy="derived_verification_opt_in")

    def compare(self, entities):
        if isinstance(entities, str):
            raise ValueError("Provide two to five separate mission identifiers.")
        entities = [_term(entity) for entity in entities]
        if not 2 <= len(entities) <= 5:
            raise ValueError("Provide two to five separate mission identifiers.")

        def read(tx):
            profiles = []
            clipped = False
            ids = set()
            for term in entities:
                node, error = self._resolve(tx, term, "Mission")
                if error:
                    return error
                if node.node_id in ids:
                    return "duplicate_selection", {"matches": [node]}, False
                ids.add(node.node_id)
                profile, limited = self._profile(tx, node)
                history, history_limited = self._history(tx, node.node_id, None, 20, False)
                profile["failure_history"] = history["documented"]
                profiles.append(profile)
                clipped |= limited or history_limited
            fields = {}
            for key in OBSERVATION_FIELDS:
                values = [profile["observed_values"][key] for profile in profiles]
                reported = [set(value) for value in values if value]
                comparison = ("missing_information" if len(reported) != len(values) else
                              "same_reported_values" if all(item == reported[0] for item in reported) else
                              "different_reported_values")
                fields[key] = {"comparison": comparison, "by_mission": values,
                               "shared_reported_values": sorted(set.intersection(*reported)) if len(reported) == len(values) else [],
                               "distinct_reported_values": sorted(set.union(*reported)) if reported else [],
                               "missing": [profile["entity"].node_id for profile, value in zip(profiles, values) if not value]}
            related = [{item["entity"].node_id for item in profile["related"]} for profile in profiles]
            return "ok", {"missions": profiles, "fields": fields,
                          "shared_connected_entity_ids": sorted(set.intersection(*related))}, clipped

        return self._run(read)


    def _inspect_evidence(self, identifier, kind, limit, view):
        identifier = _term(identifier)
        if kind not in {"node", "relationship", "claim"}:
            raise ValueError("Select a node, relationship, or claim identifier.")
        _bounded(limit, "Evidence limit", 1, 30)

        def read(tx):
            reader = EvidenceReader(tx, limit)
            matches = reader.target(identifier, kind)
            if len(matches) != 1:
                return ("not_found" if not matches else "ambiguous"), {
                    "identifier": identifier,
                    "matches": [row.get("node_id", row.get("edge_id")) for row in matches],
                }, False
            bundle, limited = reader.bundle(matches[0], kind)
            if view == "evidence":
                keys = ("target", "coverage", "citations", "missing_references")
                return "ok", {key: bundle[key] for key in keys}, limited
            if view == "conflicts":
                observed_ids = [obs["observation_id"] for obs in bundle["observations"]]
                findings, clipped = reader.conflicts(identifier, observed_ids)
                return "ok", {"target": bundle["target"], "unresolved_findings": findings,
                              "missing_references": bundle["missing_references"]}, limited or clipped
            return "ok", bundle, limited

        return self._run(read, policy="provenance_audit")

    def evidence(self, identifier, *, kind="node", limit=20):
        return self._inspect_evidence(identifier, kind, limit, "evidence")

    def provenance(self, identifier, *, kind="node", limit=20):
        return self._inspect_evidence(identifier, kind, limit, "provenance")

    def conflicts(self, identifier, *, kind="node", limit=20):
        return self._inspect_evidence(identifier, kind, limit, "conflicts")

    def dashboard(self):
        """Read aggregate counts without exposing candidate text or mixing partitions."""
        def read(tx):
            labels, claims, conflicts = defaultdict(int), {}, {}
            for row in tx.run(cypher.DASHBOARD_NODES):
                labels[row["label"]] += row["count"]
                if row["claim_status"] is not None:
                    claims[row["claim_status"]] = row["count"]
                if row["conflict_status"] is not None:
                    conflicts[row["conflict_status"]] = row["count"]
            partitions = {row["partition"]: row["count"] for row in tx.run(cypher.DASHBOARD_EDGES)}
            return "ok", {"node_count": sum(labels.values()), "relationship_count": sum(partitions.values()),
                          "node_labels": dict(labels), "relationship_partitions": partitions,
                          "engineering_claim_statuses": claims, "conflict_statuses": conflicts}, False

        return self._run(read, policy="aggregate_counts_by_partition")

    def coverage(self, path, *, limit=12):
        _bounded(limit, "Evidence limit", 1, 30)

        def read(tx):
            data, clipped = EvidenceReader(tx, limit).path_coverage(path)
            return "ok", data, clipped

        return self._run(read, policy="trusted_factual+provenance_audit")
