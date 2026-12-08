"""Validate graph integrity without modifying or pruning records."""

from collections import Counter, defaultdict, deque

from .graph_schema import stable_id


def components(ids, edges):
    adjacent = {key: set() for key in ids}
    for edge in edges:
        a, b = edge["source_node_id"], edge["target_node_id"]
        if a in adjacent and b in adjacent:
            adjacent[a].add(b)
            adjacent[b].add(a)
    remaining = set(ids)
    sizes = []
    while remaining:
        start = remaining.pop()
        queue = [start]
        size = 0
        while queue:
            key = queue.pop()
            size += 1
            neighbors = adjacent[key] & remaining
            remaining.difference_update(neighbors)
            queue.extend(neighbors)
        sizes.append(size)
    return dict(component_count=len(sizes), largest_component=max(sizes, default=0),
                isolated_nodes=sum(not neighbors for neighbors in adjacent.values()))


def acyclic(edges):
    outgoing = defaultdict(set)
    indegree = Counter()
    for edge in edges:
        a, b = edge["source_node_id"], edge["target_node_id"]
        if b not in outgoing[a]:
            outgoing[a].add(b)
            indegree.setdefault(a, 0)
            indegree[b] += 1
    ready = deque(key for key, degree in indegree.items() if not degree)
    count = 0
    while ready:
        key = ready.popleft()
        count += 1
        for target in outgoing[key]:
            indegree[target] -= 1
            if not indegree[target]:
                ready.append(target)
    return count == len(indegree)


def validate(graph):
    schema = graph.schema
    errors = list(graph.issues)
    nodes = graph.nodes
    edges = list(graph.edges.values())
    known_ids = graph.source_records | {key for key, node in nodes.items()
                                         if node["node_label"] == "SourceDocument"}
    allowed_evidence = {key for key, node in nodes.items()
                        if node["node_label"] in {"EvidenceSpan", "SourceObservation"}}
    if len({node["node_id"] for node in nodes.values()}) != len(nodes):
        errors.append("Duplicate node IDs")
    if len({edge["edge_id"] for edge in edges}) != len(edges):
        errors.append("Duplicate edge IDs")
    property_types = {"string": str, "json_array": list, "json_object": dict}
    for key, node in nodes.items():
        if (node["node_id"] != key or node["node_label"] not in schema["node_labels"]
                or not all(node.get(field) for field in schema["required_node_fields"])
                or node["schema_version"] != schema["schema_version"]):
            errors.append(f"Invalid node ID, label, version or required property: {key}")
        label_schema = schema["label_properties"].get(node["node_label"], {})
        properties = node["properties"]
        for field, kind in label_schema.get("required", {}).items():
            if not isinstance(properties.get(field), property_types[kind]):
                errors.append(f"Missing or invalid label property {field}: {key}")
        for field, kind in label_schema.get("optional", {}).items():
            if field in properties and not isinstance(properties[field], property_types[kind]):
                errors.append(f"Invalid optional label property {field}: {key}")
        if not set(node["source_ids"]) <= known_ids:
            errors.append(f"Unknown node source reference: {key}")
        for ref in node["provenance_reference"]:
            if ref.get("observation_id") and ref["observation_id"] not in allowed_evidence:
                errors.append(f"Unknown node observation reference: {key}")
    seen, cycle_groups = set(), defaultdict(list)
    for edge in edges:
        a, b = edge["source_node_id"], edge["target_node_id"]
        kind, partition, status = edge["relationship_type"], edge["partition"], edge["verification_status"]
        key = edge["edge_id"]
        identity = (a, kind, b, partition, status)
        if identity in seen or stable_id("edge", *identity) != key:
            errors.append(f"Duplicate or noncanonical edge identity: {key}")
        seen.add(identity)
        rule = schema["relationships"].get(kind)
        if (not all(edge.get(field) for field in schema["required_edge_fields"])
                or edge["schema_version"] != schema["schema_version"]):
            errors.append(f"Missing required edge properties or invalid version: {key}")
        if a not in nodes or b not in nodes or a == b:
            errors.append(f"Missing endpoint or prohibited self-loop: {key}")
        elif (not rule or nodes[a]["node_label"] not in rule["source"]
              or nodes[b]["node_label"] not in rule["target"] or partition not in rule["partitions"]):
            errors.append(f"Invalid relationship type, direction or partition: {key}")
        if status not in schema["edge_statuses"].get(partition, []):
            errors.append(f"Status incompatible with partition: {key}")
        if partition == "factual" and any(nodes.get(n, {}).get("node_label") == "EngineeringClaim" for n in (a, b)):
            errors.append(f"Claim relationship leaked into trusted edges: {key}")
        if not set(edge["evidence_ids"]) <= allowed_evidence:
            errors.append(f"Unknown edge evidence reference: {key}")
        if partition == "factual" and any(nodes.get(ref, {}).get("verification_status") == "unverified"
                                          for ref in edge["evidence_ids"]):
            errors.append(f"Unverified evidence reference in trusted edges: {key}")
        if not set(edge["source_record_ids"]) <= known_ids:
            errors.append(f"Unknown edge source reference: {key}")
        if rule and rule["acyclic"]:
            cycle_groups[kind].append(edge)
    for kind, directed in cycle_groups.items():
        if not acyclic(directed):
            errors.append(f"Prohibited cycle: {kind}")
    actual_canonical = {key for key, node in nodes.items() if node["canonical_entity_id"]}
    if actual_canonical != graph.expected_canonical_ids or any(
            nodes[key]["canonical_entity_id"] != key for key in actual_canonical):
        errors.append("Canonical ID preservation failed")
    actual_claims = {key: node["verification_status"] for key, node in nodes.items()
                     if node["node_label"] == "EngineeringClaim"}
    if actual_claims != graph.expected_claims:
        errors.append("Claim ID or verification status preservation failed")
    for key in actual_claims:
        span_id = nodes[key]["properties"].get("evidence_span_id")
        if span_id not in allowed_evidence or not any(
                edge["source_node_id"] == key and edge["target_node_id"] == span_id
                and edge["relationship_type"] == "SUPPORTED_BY" and edge["verification_status"] == actual_claims[key]
                for edge in edges):
            errors.append(f"Claim span or status not preserved: {key}")
    conflicts = {key for key, node in nodes.items() if node["node_label"] == "ConflictFinding"}
    if conflicts != graph.expected_conflicts:
        errors.append("Conflict ID preservation failed")
    for key in conflicts:
        finding = nodes[key]["properties"]["conflict"]
        sides = [finding["left"], finding["right"]]
        expected = {side["observation_id"] for side in sides}
        connected = {e["source_node_id"] for e in edges
                     if e["target_node_id"] == key and e["relationship_type"] == "HAS_CONFLICT"}
        if expected != connected or nodes[key]["verification_status"] != "unresolved":
            errors.append(f"Conflict observation edges or status not preserved: {key}")
        for side in sides:
            observation = nodes.get(side["observation_id"], {}).get("properties", {}).get("observation", {})
            field = finding["field"]
            fields = ("planned_launch_date", "launch_date") if field == "launch_timing" else (field,)
            if not any(side["value"] in observation.get("values", {}).get(f, []) for f in fields):
                errors.append(f"Conflict value not present in the source observation: {key}")
    topology = components(nodes, edges)
    warnings = []
    if topology["isolated_nodes"]:
        warnings.append(f"{topology['isolated_nodes']} isolated nodes retained")
    if topology["component_count"] > 1:
        warnings.append(f"{topology['component_count']} connected components retained")
    return dict(status="failed" if errors else "passed_with_warnings" if warnings else "passed",
                errors=sorted(errors), warnings=warnings)


def distribution(values):
    return dict(sorted(Counter(values).items()))


def statistics(graph):
    nodes = list(graph.nodes.values())
    edges = list(graph.edges.values())
    factual = [edge for edge in edges if edge["partition"] == "factual"]
    return dict(schema_version=graph.schema["schema_version"], input_counts=graph.input_counts,
                node_count=len(nodes), edge_count=len(edges),
                node_labels=distribution(node["node_label"] for node in nodes),
                edge_types=distribution(edge["relationship_type"] for edge in edges),
                edge_partitions=distribution(edge["partition"] for edge in edges),
                node_statuses=distribution(node["verification_status"] for node in nodes),
                edge_statuses=distribution(edge["verification_status"] for edge in edges),
                claim_statuses=distribution(graph.expected_claims.values()),
                conflict_categories=distribution(node["properties"]["conflict"]["finding"]
                                                 for node in nodes if node["node_label"] == "ConflictFinding"),
                topology=components(graph.nodes, edges),
                factual_topology=components(graph.nodes, factual),
                coverage=dict(edges_with_evidence=sum(bool(edge["evidence_ids"]) for edge in edges),
                              edges_with_evidence_spans=sum(any(graph.nodes.get(ref, {}).get("node_label") == "EvidenceSpan"
                                  for ref in edge["evidence_ids"]) for edge in edges),
                              edges_with_provenance=sum(bool(edge["source_record_ids"] or edge["provenance_reference"])
                                                        for edge in edges),
                              nodes_with_provenance=sum(bool(node["source_ids"] or node["provenance_reference"])
                                                        for node in nodes)))
