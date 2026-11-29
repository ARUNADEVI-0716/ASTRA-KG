# Seed data dictionary

The validator reads UTF-8 CSVs, including files with a UTF-8 BOM. All listed headers are required. Values are trimmed for validation and compared case-sensitively. Values are required unless marked optional. Identifiers are opaque strings. The current schema has no date, numeric, or Boolean columns.

## missions.csv

| Column | Type | Description |
| --- | --- | --- |
| `mission_id` | Identifier | Primary identifier for the mission. |
| `name` | Text | Mission name. |
| `agency` | Text | Responsible agency as recorded in the seed. |
| `destination` | Text | Mission destination. |
| `type` | Text | Mission or spacecraft type. |
| `outcome` | Category | `Failed`, `Partial success`, `Objectives achieved`, or `Landing failed`. |
| `source_ids` | Optional identifier list | Semicolon-delimited references to `sources.source_id`. |

## failures.csv

| Column | Type | Description |
| --- | --- | --- |
| `failure_id` | Identifier | Primary identifier for the failure. |
| `mission_id` | Identifier | Foreign key to `missions.mission_id`. |
| `mechanism` | Text | Recorded description of the failure mechanism. |
| `subsystem` | Text | Subsystem associated with the mechanism. |
| `source_id` | Optional identifier | Reference to `sources.source_id`. |
| `certainty` | Category | `confirmed root cause` or `documented mechanism`. |

## lessons.csv

| Column | Type | Description |
| --- | --- | --- |
| `lesson_id` | Identifier | Primary identifier for the lesson. |
| `failure_id` | Identifier | Foreign key to `failures.failure_id`. Multiple lessons can refer to one failure. |
| `lesson` | Text | Derived engineering lesson. |
| `verification_task` | Optional text | Proposed verification activity associated with the lesson. |
| `source_id` | Optional identifier | Reference to `sources.source_id` for the supporting evidence. |
| `review_status` | Category | `derived; review required`. |

## sources.csv

| Column | Type | Description |
| --- | --- | --- |
| `source_id` | Identifier | Primary identifier for a source catalog entry. |
| `publisher` | Text | Organization credited with publishing the source. |
| `title` | Text | Catalog title for the source document or page. |
| `url` | HTTP(S) URL | Source location. Validation checks basic syntax without fetching the URL. |

## relationships.csv

| Column | Type | Description |
| --- | --- | --- |
| `subject_id` | Identifier | Origin endpoint. The predicate determines the target table. |
| `predicate` | Category | Directed relationship type, defined below. |
| `object_id` | Identifier | Destination endpoint. The predicate determines the target table. |
| `source_id` | Optional identifier | Reference to `sources.source_id`. |
| `review_status` | Category | `source supported` or `derived`. |

Relationship rows have no primary ID. The validator detects repeated full rows, allowing distinct evidence records for the same edge.

| Predicate | Subject → object | Additional consistency check |
| --- | --- | --- |
| `FOLLOWS_ON_FROM` | Mission → mission | The direction goes from the follow-on mission to the earlier mission. |
| `EXPERIENCED` | Mission → failure | The failure's `mission_id` must match the subject. |
| `SUGGESTS_LESSON` | Failure → lesson | The lesson's `failure_id` must match the subject. |
