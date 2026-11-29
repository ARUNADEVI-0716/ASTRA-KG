# NASA NTRS technical report collection

ASTRA-KG uses the public NASA Technical Reports Server to build a separate catalog of engineering citations. Data is provided by the NASA Scientific and Technical Information Program. Public search access and full-text distribution rights are separate. Review the citation's rights and availability metadata when using a record. [NTRS](https://ntrs.nasa.gov/) · [NASA STI API documentation and terms](https://sti.nasa.gov/docs/STI_Open_API_Documentation_20210426.pdf)

## Run the collector

Run from the repository root in PowerShell with Python 3.11.

```powershell
python -m pipeline.collectors.nasa_ntrs_collector --limit 20 --page-size 2 --interval 2
python -m unittest discover -s tests -v
```

The limit is the desired total set of unique citation IDs. Rerun with the same target after a failure to resume towards it. Choose up to 100 after reviewing the pilot, and narrow the search with repeatable `--term` values when needed. `--page-size` and `--pages-per-query` control the number of results per request and the maximum pages searched per term. The CLI defaults to a 25-second socket timeout and two retries. It sends one request at a time with at least two seconds between requests, uses exponential backoff for transient failures, and honors `Retry-After`. Set `NTRS_CONTACT` to a project URL or contact address to include it in the User-Agent for recurring use.

## Verified API contract

The current Swagger specification exposes `POST /api/citations/search` with a JSON body. The collector uses `title`, `distribution: PUBLIC`, `highlight: false`, and a `page` object with `size` and `from`. Searches are drawn from [nasa_ntrs_queries.json](../pipeline/collectors/nasa_ntrs_queries.json) and paged in round-robin order. The collector reads `results` and the `stats.total` and `stats.estimate` pagination fields. Search rank and offsets can shift as NASA updates its index. The per-term page cap plus ID deduplication bound the effects of overlapping or shifting results. [Current NTRS OpenAPI](https://ntrs.nasa.gov/api/openapi/)

| Export field | Source and interpretation |
| --- | --- |
| `ntrs_id`, `ntrs_record_url` | Citation `id` and canonical citation page. NASA's live results included both integers and decimal strings for IDs. Both forms are keyed by the same integer. |
| `title`, `abstract` | Native citation metadata. An abstract alone provides limited evidence. |
| `authors` | Names from `authorAffiliations[].meta.author.name`. |
| `publication_dates` | Values from `publications[].publicationDate`. Other dates such as submission and distribution have different meanings. |
| `center` | NASA-provided catalog center object, which can also describe a legacy collection. |
| `document_type`, `document_type_details` | `stiType` and `stiTypeDetails`. NTRS types include technical reports, conference papers and other publications. |
| `subject_categories`, `keywords` | `subjectCategories` and `keywords`, preserved as lists. |
| `mission_references` | Reserved and blank. The citation schema gives no dedicated mission field. Mission references can be read in the source title or abstract when explicitly stated there. |
| `distribution`, `distribution_date`, `dissemination` | `distribution`, `distributionDate`, and `disseminated`. |
| `downloads_available`, `only_abstract` | `downloadsAvailable` and `onlyAbstract`, preserving explicit false values. |
| `pdf_urls` | Non-draft `downloads[].links.pdf`, or the original link when the MIME type is PDF. Relative paths are resolved on the NTRS domain. The collector performs no downloads. |
| `copyright`, `license_type` | NASA's structured copyright object and its explicit `licenseType`, when present. Public distribution does not fill in missing license information. |
| `report_numbers`, `source_identifiers`, `legacy_accession_number` | `otherReportNumbers`, `sourceIdentifiers`, and `legacyMeta.accessionNumber`. |
| `retrieved_at`, `search_terms`, `retrieval_history` | Collector UTC timestamp, matching terms observed during collection, and history pointing to run response files. |

Blank or absent optional metadata remains blank. The API placeholder “No abstract available” is also excluded from abstract completeness. Malformed optional values are counted separately by API field path. Invalid IDs, titles, or distribution fields are reported as extraction errors and excluded. The citation ID is the deduplication key. If a citation repeats, the latest observation supplies the metadata and the consolidated row retains search terms and retrieval history from all observations.

## Artifacts and recovery

- `data/raw/nasa_ntrs/run-*/` contains the run configuration, original response bodies, page checkpoints, and final status. The archives are ignored by Git by default.
- `data/processed/nasa_ntrs_reports.csv` is rebuilt from committed page checkpoints. CSV cells containing arrays and objects use JSON encoding.
- `data/evaluation/nasa_ntrs_collection_report.json` records coverage, duplicate hits, run counts, request failures, and field extraction errors.

The collector uses a shared archive lock and atomic file replacement. A rerun starts a fresh archive and scans the search pages again. Committed citations count toward the requested target. The last page may be requested again if the process was interrupted before its checkpoint was saved. API rank and titles are discovery signals. A citation's relevance and its ability to support specific claims require review against its content.

## Live pilot and relevance review

The initial run saved 20 citations from 22 hits. Two citations used decimal-string IDs despite the numeric OpenAPI schema. A follow-up using the corrected parser recovered both citations, producing 22 unique records across 26 hits and 14 requests. Two additional hits repeated known IDs. Both runs and the initial extraction errors were retained. No PDFs were downloaded. [Consolidated CSV](../data/processed/nasa_ntrs_reports.csv) · [Quality report](../data/evaluation/nasa_ntrs_collection_report.json)

Metadata screening used the title, subject categories, and abstract where available. Twenty citations directly addressed one or more target engineering topics. None were clearly off-topic. Two presentations remain unresolved because their records lacked an abstract and their titles and categories were too broad to establish aerospace engineering applicability or substantive scope. They remain in the catalog as review candidates. [Systems engineering presentation](https://ntrs.nasa.gov/citations/20150005457) · [Space Mission Design presentation](https://ntrs.nasa.gov/citations/20205010266)

Examples include the TSS-1R investigation board citation, the SERT 2 electrical power technical memorandum, and NASA's spacecraft thermal control special publication. These classifications describe what the metadata supports. Engineering findings and any mission failure claims require review of the source documents. [TSS-1R](https://ntrs.nasa.gov/citations/19970011947) · [SERT 2](https://ntrs.nasa.gov/citations/19710010996) · [Spacecraft thermal control](https://ntrs.nasa.gov/citations/19730018163)

To expand after reviewing the pilot, raise the total target. This example preserves the existing archives and allows a wider sample. No 100-record run was performed in this milestone.

```powershell
python -m pipeline.collectors.nasa_ntrs_collector --limit 100 --page-size 5 --interval 2
```
