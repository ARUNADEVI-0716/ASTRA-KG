# ASTRA-KG project scope

ASTRA-KG will organize space mission history and engineering evidence into a graph for research, exploration, and engineering review. Milestone 1 adds the repository scaffold, configuration template, and documentation around the existing prototype CSVs. All functional requirements below are planned.

## Functional requirements

| Capability | Expected behavior |
| --- | --- |
| Mission exploration | Browse missions and related failures, lessons, and sources in an interactive graph. |
| Failure pattern discovery | Compare documented failure mechanisms and subsystems across missions and surface supporting cases. |
| Risk and lesson recommendations | Use a mission profile to suggest relevant risks and lessons, with supporting cases and review status. |
| Verification checklists | Draft reviewable checks with links to the source claims and lessons that motivate each item. |
| Temporal contradictions | Flag potentially incompatible claims with dates and citations for review. |
| Technology evolution | Trace documented technology changes and distinguish supported inheritance links from inferred ones. |
| What-if analysis | Show possible effects of hypothetical subsystem changes and make assumptions and affected relationships explicit. |
| Coverage and uncertainty | Surface missing evidence, conflicting claims, and uncertainty in graph records. |
| GraphRAG | Retrieve relevant graph facts and supporting evidence, cite them in answers, and indicate when evidence is insufficient. |
| Graph expansion | Collect and stage new source material for review, preserve provenance, and track changes to graph records. |

## Evidence and provenance

The seed uses source identifiers to connect records to a source catalog with publishers, titles, and URLs. Future processing should carry those identifiers into graph records and reference the supporting passage or document section when available. Keep claim dates, source dates, certainty, and review status where available. Distinguish source-supported assertions from inferred links and derived recommendations, and retain competing claims for review. Treat missing evidence as unknown.

## Proposed differentiators

- Evidence traceability across exploration, analysis, recommendations, and question answering.
- A shared graph linking mission history, subsystem failures, engineering lessons, and proposed verification tasks.
- Explicit treatment of time, disagreement, and evidence gaps alongside reviewable hypothetical scenarios.

## Limitations

- The prototype contains four missions, three failure records, four lessons, eight relationships, and seven source entries. It provides limited coverage and cannot support general failure-rate estimates.
- Seed source entries are references. Source content, claim support, and coverage have not been independently verified in this milestone.
- Recommendations, checklists, and hypothetical impacts are intended for expert review. Aerospace decision-making performance has not been validated.
- The project makes no claim of worldwide originality.
