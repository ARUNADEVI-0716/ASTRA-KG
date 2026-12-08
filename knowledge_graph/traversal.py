"""Bounded graph exploration over policy-filtered one-hop reads."""

from collections import defaultdict

from .entity_queries import ADJACENCY
from .query_models import GraphEdge, GraphNode, GraphPath

FANOUT = 64
ROW_CAP = 768
STATE_CAP = 128


def adjacency(tx, frontier, direction, types=(), labels=()):
    rows = tx.run(ADJACENCY[direction], frontier=sorted(set(frontier)), types=list(types),
                  labels=list(labels), fanout=FANOUT + 1, cap=ROW_CAP + 1).data()
    groups = defaultdict(list)
    truncated = len(rows) > ROW_CAP
    for row in rows[:ROW_CAP]:
        neighbors = groups[row["id"]]
        if len(neighbors) == FANOUT:
            truncated = True
            continue
        edge = GraphEdge.from_props(row["edge"])
        node = GraphNode.from_props(row["node"])
        ends = (edge.source_node_id, edge.target_node_id)
        expected = (row["id"], node.node_id)
        valid = (ends == expected if direction == "outgoing" else
                 ends[::-1] == expected if direction == "incoming" else
                 ends == expected or ends[::-1] == expected)
        if not valid or edge.partition != "factual" or node.entity_type == "EngineeringClaim":
            raise RuntimeError("Unexpected traversal row violates the graph policy")
        neighbors.append((node, edge))
    return groups, truncated


def neighbours(tx, start, depth, limit, direction, types, labels):
    nodes, edges = {start.node_id: start}, {}
    frontier = [start.node_id]
    truncated = False
    for _ in range(depth):
        if not frontier:
            break
        groups, clipped = adjacency(tx, frontier, direction, types, labels)
        truncated |= clipped
        next_ids = []
        for key in frontier:
            for node, edge in groups.get(key, ()):
                if edge.edge_id in edges:
                    continue
                if len(edges) == limit:
                    return {"nodes": list(nodes.values()), "edges": list(edges.values())}, True
                edges[edge.edge_id] = edge
                if node.node_id not in nodes:
                    nodes[node.node_id] = node
                    next_ids.append(node.node_id)
        frontier = sorted(next_ids)
    return {"nodes": list(nodes.values()), "edges": list(edges.values())}, truncated


def paths(tx, start, target, depth, limit, direction, types):
    state = [((start.node_id,), ())]
    found = []
    truncated = False
    shortest_guaranteed = True
    nodes, edges = {start.node_id: start, target.node_id: target}, {}
    if start.node_id == target.node_id:
        found.append(GraphPath((start.node_id,), (), 0))
        state = []
    for length in range(1, depth + 1):
        if not state:
            break
        groups, clipped = adjacency(tx, [ids[-1] for ids, _ in state], direction, types)
        truncated |= clipped
        if not found and truncated:
            shortest_guaranteed = False
        new_state = []
        for ids, used in state:
            for node, edge in groups.get(ids[-1], ()):
                if node.node_id in ids:
                    continue
                nodes[node.node_id] = node
                edges[edge.edge_id] = edge
                next_ids, next_edges = (*ids, node.node_id), (*used, edge.edge_id)
                if node.node_id == target.node_id:
                    if len(found) <= limit:
                        found.append(GraphPath(next_ids, next_edges, length))
                elif length < depth:
                    if len(new_state) == STATE_CAP:
                        truncated = True
                    else:
                        new_state.append((next_ids, next_edges))
        if len(found) > limit:
            truncated = True
            break
        if not found and truncated:
            shortest_guaranteed = False
        state = new_state
    found = found[:limit]
    return {"paths": found, "shortest_guaranteed": shortest_guaranteed if found else None,
            "nodes": [nodes[key] for key in sorted({key for p in found for key in p.node_ids})],
            "edges": [edges[key] for key in sorted({key for p in found for key in p.edge_ids})]}, truncated
