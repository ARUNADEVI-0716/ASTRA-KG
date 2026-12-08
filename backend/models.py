"""Pydantic request and response contracts for the versioned API."""

from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from knowledge_graph.evidence import Citation
from knowledge_graph.query_models import GraphEdge, GraphNode, GraphPath, QueryMetadata


Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Direction = Literal["incoming", "outgoing", "both"]
SearchMode = Literal["id", "exact", "insensitive", "partial", "alias"]
EvidenceKind = Literal["node", "relationship", "claim"]
Scenario = Literal["degradation", "unavailability"]
Intent = Literal["advisor", "checklist", "temporal", "technology", "impact", "uncertainty",
                 "patterns", "profile", "compare", "path", "failure"]
ObservationField = Literal["launch_date", "planned_launch_date", "mission_end_date",
                           "mission_status", "mission_outcome", "launch_vehicle", "agency"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompareRequest(Input):
    entities: Annotated[list[Term], Field(min_length=2, max_length=5)]

    @model_validator(mode="after")
    def unique_entities(self):
        if len({entity.casefold() for entity in self.entities}) != len(self.entities):
            raise ValueError("Supply distinct entity identifiers.")
        return self


class PathRequest(Input):
    start: Term
    target: Term
    depth: Annotated[int, Field(ge=1, le=3, strict=True)] = 3
    limit: Annotated[int, Field(ge=1, le=20, strict=True)] = 3
    direction: Direction = "both"
    relationship_types: Annotated[list[Term], Field(max_length=10)] = Field(default_factory=list)
    include_coverage: bool = False

    @model_validator(mode="after")
    def coverage_limit(self):
        if self.include_coverage and self.limit > 5:
            raise ValueError("Paths with evidence coverage are limited to five results.")
        return self


class ChatContext(Input):
    entity_ids: Annotated[tuple[Term, ...], Field(max_length=5)] = ()
    intent: Intent | None = None
    field: ObservationField | None = None
    choices: Annotated[tuple[Term, ...], Field(max_length=12)] = ()
    remaining_ids: Annotated[tuple[Term, ...], Field(max_length=5)] = ()
    choice_position: Annotated[int, Field(ge=0, le=5, strict=True)] = 0
    awaiting_entities: bool = False

    @model_validator(mode="after")
    def context_valid(self):
        if ((self.choices or self.awaiting_entities) and self.intent is None
                or self.choice_position > len(self.remaining_ids)):
            raise ValueError("Invalid clarification context.")
        return self


class ChatRequest(Input):
    question: Question
    context: ChatContext | None = None


class ApiError(BaseModel):
    code: str
    message: str
    details: dict = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ApiError


T = TypeVar("T")


class Result(BaseModel, Generic[T]):
    status: str
    data: T
    metadata: QueryMetadata


class SearchPage(BaseModel):
    matches: list[GraphNode]
    ambiguous: bool
    offset: int
    limit: int
    next_offset: int | None
    window_exhausted: bool


class Link(BaseModel):
    entity: GraphNode
    relationship: GraphEdge


class Observation(BaseModel):
    observation_id: str
    source_record_id: str
    url: str | None = None
    source_urls: list[str] = Field(default_factory=list)
    retrieved_at: str | None = None
    source_date_text: str | None = None
    values: dict[str, list[str] | None]


class Profile(BaseModel):
    entity: GraphNode
    related: list[Link]
    source_observations: list[Observation]
    observed_values: dict[str, list[str] | None]
    audit: dict[str, int]


class DocumentedFailure(BaseModel):
    mission: GraphNode
    failure: GraphNode
    relationship: GraphEdge
    related: list[Link]


class ComparedProfile(Profile):
    failure_history: list[DocumentedFailure]


class ComparedField(BaseModel):
    comparison: str
    by_mission: list[list[str] | None]
    shared_reported_values: list[str]
    distinct_reported_values: list[str]
    missing: list[str]


class Comparison(BaseModel):
    missions: list[ComparedProfile]
    fields: dict[str, ComparedField]
    shared_connected_entity_ids: list[str]


class GraphData(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class Coverage(BaseModel):
    classification: Literal["direct_evidence", "indirect_provenance", "missing"]
    direct_span_count: int
    document_count: int
    observation_count: int


class CoverageElement(Coverage):
    kind: Literal["node", "relationship"]
    identifier: str


class PathCoverage(BaseModel):
    elements: list[CoverageElement]
    counts: dict[str, int]


class PathData(GraphData):
    paths: list[GraphPath]
    shortest_guaranteed: bool | None
    evidence_coverage: list[PathCoverage] | None = None


class MissingReference(BaseModel):
    reference_id: str
    reason: str


class EvidenceData(BaseModel):
    target: GraphNode | GraphEdge
    coverage: Coverage
    citations: list[Citation]
    missing_references: list[MissingReference]


class ProvenanceData(EvidenceData):
    observations: list[Observation]
    links: list[GraphEdge]
    source_nodes: list[GraphNode]
    observation_document_matches: dict[str, list[str]]
    source_record_matches: dict[str, list[str]]


class ConflictSide(BaseModel):
    stored_reference: dict
    observation: Observation | None


class Conflict(BaseModel):
    finding_id: str
    field: str
    category: str
    verification_status: str
    sides: list[ConflictSide]


class ConflictData(BaseModel):
    target: GraphNode | GraphEdge
    unresolved_findings: list[Conflict]
    missing_references: list[MissingReference]


class IntelligenceItem(BaseModel):
    # Feature-specific support traces retain their existing service shapes.
    model_config = ConfigDict(extra="allow")

    classification: str
    citations: list[dict] = Field(default_factory=list)


class IntelligenceData(BaseModel):
    model_config = ConfigDict(extra="allow")

    feature: str
    subject: GraphNode | GraphEdge | str | list[GraphNode]
    items: list[IntelligenceItem]
    gaps: list[str]


class Pattern(BaseModel):
    model_config = ConfigDict(extra="allow")

    pattern_id: str
    name: str
    type: str
    classification: Literal["derived_pattern_interpretation"]
    score: float
    distinct_mission_support_count: int
    mission_ids: list[str]
    shared_entity: GraphNode
    cases: list[dict]


class PatternData(BaseModel):
    patterns: list[Pattern]
    documented_failure_count: int
    limitations: list[str]


class Statement(BaseModel):
    statement_id: str
    text: str
    classification: str
    citation_ids: list[str]
    paths: list[GraphPath]


class ChatCitation(BaseModel):
    document_id: str | None
    observation_id: str | None
    source_record_id: str | None
    evidence_span_id: str | None
    url: str | None
    title: str | None
    page_number: int | None
    section_heading: str | None
    source_field: str | None
    start_offset: int | None
    end_offset: int | None
    offset_basis: str | None
    verification_status: str | None
    evidence_status: str | None
    unavailable_fields: list[str] | None


class ChatResponse(BaseModel):
    status: Literal["answered", "partial", "clarification", "abstained"]
    intent: Intent | Literal["unsupported"]
    answer: str
    statements: list[Statement]
    citations: dict[str, ChatCitation]
    supporting_paths: list[GraphPath]
    uncertainty: list[str]
    clarification_options: list[GraphNode]
    context: ChatContext
    provider: str
    provider_status: str
    retrieved_statements: int
    retrieval_ms: float
    generation_ms: float
    latency_ms: float


class Dashboard(BaseModel):
    node_count: int
    relationship_count: int
    node_labels: dict[str, int]
    relationship_partitions: dict[str, int]
    engineering_claim_statuses: dict[str, int]
    conflict_statuses: dict[str, int]


class Health(BaseModel):
    status: Literal["alive", "ready"]
    database_version: str | None = None
