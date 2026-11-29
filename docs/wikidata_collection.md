# Wikidata space mission collection

Milestone 3.1 collects Wikidata metadata for mission discovery and catalog enrichment. The collector writes separate snapshots and does not update the prototype CSVs. Wikidata is a secondary source for this workflow. Engineering claims and mission outcomes require review against primary evidence.

## Run the collector

From the repository root with Python 3.11, run the incremental collector. `--limit` is the total unique-ID target, between 1 and 100, including IDs already archived.

```sh
python -m pipeline.collectors.wikidata_dataset --limit 100 --page-size 10 --interval 2
python -m pipeline.collectors.wikidata_dataset --merge-only
python -m unittest discover -s tests -v
```

The public [Wikidata Query Service](https://query.wikidata.org/sparql) receives one request at a time. The CLI defaults to a 25-second socket timeout, two retries after transient network errors, HTTP 429 or HTTP 5xx, and a two-second delay between requests. Retries use exponential backoff and honor `Retry-After`. A server-requested delay above 60 seconds ends the request rather than retrying early. Malformed responses and other HTTP 4xx errors end collection at the failed request. `--page-size`, `--timeout`, `--retries`, and `--interval` adjust these settings. Set `WIKIDATA_CONTACT` to a project URL or contact email to append it to the application User-Agent for repeated use. See [Wikimedia's User-Agent policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy).

## Discovery and coverage

The collector cycles through six discovery scopes. Within each scope the query returns distinct entity URLs in lexical order with an explicit limit and offset. It queries metadata for bounded batches of selected IDs, and only one CSV row is written per QID. Selection order is deterministic for unchanged Wikidata query results. Wikidata is editable, so concurrent changes or index lag can shift offset pages and change results between runs. A run can finish below the requested limit if the candidate scopes are exhausted.

| Scope | Wikidata selection |
| --- | --- |
| Lunar and Mars | Items in the [space mission](https://www.wikidata.org/wiki/Q2133344), [spaceflight](https://www.wikidata.org/wiki/Q5916), or [spacecraft](https://www.wikidata.org/wiki/Q40218) class families with [destination point](https://www.wikidata.org/wiki/Property:P1444) set to the [Moon](https://www.wikidata.org/wiki/Q405) or [Mars](https://www.wikidata.org/wiki/Q111), respectively. |
| Planetary exploration | [Space probe](https://www.wikidata.org/wiki/Q26529) and subclasses. |
| Space telescopes | [Space telescope](https://www.wikidata.org/wiki/Q148578) and subclasses. |
| Crewed missions | [Human spaceflight](https://www.wikidata.org/wiki/Q752783) and subclasses. |
| Other scientific missions | [Research satellite](https://www.wikidata.org/wiki/Q105839698) and subclasses. |

Scoping follows the entity's [instance of](https://www.wikidata.org/wiki/Property:P31) and the class hierarchy through [subclass of](https://www.wikidata.org/wiki/Property:P279). Classification varies across Wikidata. For example, a telescope or probe item can describe the hardware and the mission in the same entry. Some lunar and Mars missions lack a direct destination statement, so this approach can miss them. The sample supports catalog exploration and does not measure the population of historic space missions. The [Wikidata Space WikiProject query examples](https://www.wikidata.org/wiki/Wikidata:WikiProject_Space/Queries) illustrate related discovery and launch date patterns.

## Extracted schema

| CSV field | Mapping |
| --- | --- |
| `wikidata_id` | QID from the returned mission entity URI. |
| `mission_name`, `mission_description` | English `rdfs:label` and `schema:description`. |
| `operating_agency` | Operator. [P137](https://www.wikidata.org/wiki/Property:P137) |
| `launch_date` | UTC spacecraft launch date and point-in-time qualifiers on rocket launch statements. [P619](https://www.wikidata.org/wiki/Property:P619), [P793](https://www.wikidata.org/wiki/Property:P793), [Q797476](https://www.wikidata.org/wiki/Q797476), [P585](https://www.wikidata.org/wiki/Property:P585) |
| `end_date` | Point in time or end-time qualifier on an explicit mission termination event. [P585](https://www.wikidata.org/wiki/Property:P585), [P582](https://www.wikidata.org/wiki/Property:P582) |
| `mission_type` | Direct instance-of values. [P31](https://www.wikidata.org/wiki/Property:P31) |
| `destination` | Direct or rocket-launch-qualified destination point. [P1444](https://www.wikidata.org/wiki/Property:P1444) |
| `spacecraft` | Stated vessel, explicitly typed spacecraft part, or the item itself when explicitly classified as spacecraft. [Property audit](wikidata_property_mapping.md) |
| `launch_vehicle` | Space launch vehicle. [P375](https://www.wikidata.org/wiki/Property:P375) |
| `country` | Explicit country statement. [P17](https://www.wikidata.org/wiki/Property:P17) |
| `mission_status` | Reserved and empty because a reliable general mapping is unavailable. |
| `state_of_use` | Explicit state of use for the Wikidata item. [P5817](https://www.wikidata.org/wiki/Property:P5817) |
| `parent_astronomical_body` | Explicit parent body, stored separately from destination. [P397](https://www.wikidata.org/wiki/Property:P397) |
| `official_website` | Official website URL. [P856](https://www.wikidata.org/wiki/Property:P856) |
| `wikidata_source_url`, `retrieved_at` | Wikidata item page and UTC timestamp of metadata retrieval. |

Each populated metadata cell contains a JSON array of objects with a `value` and an optional English `label`. The value is the lexical value or URI as returned by WDQS. Identifier, source URL, and timestamp columns are scalar. Unknown or absent metadata produces a blank cell. Dates retain the returned lexical form. The export does not expose date precision, rank, or claim-level references, and the source URL identifies the Wikidata item. See the [property audit](wikidata_property_mapping.md) for verified mappings and coverage.

## Artifacts and pilot result

The [first pilot report](../data/evaluation/wikidata_collection_report.json) and [audit pilot report](../data/evaluation/wikidata_query_audit_report.json) remain separate historical records. Both live pilots returned the same 20 Wikidata IDs.

| Output | Contents |
| --- | --- |
| `data/raw/wikidata/run-*/` | One archive per attempt, with a start record, numbered raw SPARQL responses, completed `batch-*.csv` checkpoints, and `missions.csv` and `collection_report.json` when finalization reaches those steps. |
| `data/processed/wikidata_missions.csv` | Consolidated CSV with one row per QID and a JSON `retrieval_history` column. |
| `data/evaluation/wikidata_consolidated_report.json` | Field completeness, distinct IDs, duplicate observations, per-run counts, and failures. Completeness is undefined for zero rows. |

The consolidated CSV unions distinct values per QID and field. Each value uses the latest available label. Each observation retains its archive path, Wikidata page URL, and retrieval time. The row-level retrieval time is the most recent observation. A later blank field does not erase an earlier observation. Arrays can therefore contain conflicting values from different dates. The original pilot's direct `P582` values and unsupported mission status values are excluded from the consolidated fields and remain available in the original snapshots.

After an interruption or endpoint failure, rerun the same command. The collector rebuilds from committed batches, scans discovery pages again, and skips metadata requests for IDs already archived. A response received before its batch was committed may be requested again. Reaching a lower target than the existing ID count leaves all observed IDs in the consolidated dataset. The command exits nonzero if collection fails or falls short of its target, and Ctrl+C returns exit code 130. The consolidated outputs can be rebuilt independently of the network. Automated tests use mocked responses and temporary output paths.

The first incremental live run added 80 IDs to reach 100 unique IDs across 120 observations. One metadata request disconnected and succeeded on retry. The report includes the consolidated CSV's SHA-256. Run folders are ignored by Git by default and are required to reproduce the consolidated dataset without the network.
