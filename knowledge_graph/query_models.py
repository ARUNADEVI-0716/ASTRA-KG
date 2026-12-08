"""JSON-ready graph traversal response contracts."""

from dataclasses import dataclass
import json


@dataclass(frozen=True)
class QueryMetadata:
    elapsed_ms: float
    policy: str = "trusted_factual"
    truncated: bool = False


@dataclass(frozen=True)
class QueryResponse:
    status: str
    data: dict
    metadata: QueryMetadata


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    canonical_entity_id: str | None
    name: str
    entity_type: str
    verification_status: str
    source_ids: tuple
    aliases: tuple
    resolution_status: str | None
    description: str | None

    @classmethod
    def from_props(cls, row):
        metadata = json.loads(row.get("properties", "{}"))
        return cls(row["node_id"], row.get("canonical_entity_id"), row["name"], row["node_label"],
                   row["verification_status"], tuple(row.get("source_ids", ())), tuple(metadata.get("aliases", ())),
                   metadata.get("resolution_status"), row.get("description"))


@dataclass(frozen=True)
class GraphEdge:
    edge_id: str
    source_node_id: str
    target_node_id: str
    relationship_type: str
    partition: str
    verification_status: str
    source_record_ids: tuple
    evidence_ids: tuple

    @classmethod
    def from_props(cls, row):
        return cls(*(row[key] for key in ("edge_id", "source_node_id", "target_node_id",
                                         "relationship_type", "partition", "verification_status")),
                   tuple(row.get("source_record_ids", ())), tuple(row.get("evidence_ids", ())))


@dataclass(frozen=True)
class GraphPath:
    node_ids: tuple
    edge_ids: tuple
    length: int
