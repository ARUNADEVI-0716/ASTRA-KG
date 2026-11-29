# NASA LLIS public lesson pilot

## Website inspection

The public LLIS home page and the stable `/lesson/<id>` URL returned the same small HTML shell. The HTML declares an Ember application configuration and loads `assets/vendor.js` and `assets/llis.js`. It contains no lesson body. The public client treats `lesson` as a singular route and fills the detail view from `GET /llis/lesson/<id>`. Inspection of lesson 641 confirmed that this direct read-only route returns JSON with `found`, `_id`, and `_source` without authentication. The public detail screen groups Lesson Info, Driving Event, Lesson(s) Learned, Recommendation(s), Evidence of Recurrence Control Effectiveness, Program Relation, Program/Project Phase, Mission Directorate(s), Topic(s), and attachments where available. The application data includes HTML fragments for narrative sections. [LLIS homepage](https://llis.nasa.gov/) · [Public lesson 641](https://llis.nasa.gov/lesson/641)

The public interface has a term search and facets for NASA center, topic, mission directorate, and lesson year. The JavaScript search controller configures 30 results per page, and result links expose numeric IDs through `/lesson/<id>`. The pilot uses already identified public IDs. Search and pagination are documented here for future discovery work.

NASA's Open Data Portal entry links to the LLIS website as an HTML resource. NASA MIKA identifies an internal spreadsheet and describes a public browser scraper with at least one second between requests. No supported public LLIS API or bulk public download was identified in those sources. The JSON route is an implementation detail of the public UI and may change. Because it already provides the browser's lesson data, this pilot needs no browser automation or Selenium dependency. [NASA Open Data Portal](https://data.nasa.gov/dataset/nasa-engineering-network-lessons-learned) · [NASA MIKA LLIS instructions](https://nasa.github.io/mika/data/LLIS.html)

The observed robots file returned an empty disallow rule. Each run checks robots again, saves one actual HTML shell, uses a descriptive User-Agent, and waits two seconds by default between sequential requests with a minimum of one second. Retries are bounded, honor `Retry-After`, and stop the pilot on access or throttling failure. The collector never follows redirects or uses authentication. Attachment names, descriptions and URLs are stored as metadata. Link availability and rights to distribute attached files were outside the pilot. [LLIS robots.txt](https://llis.nasa.gov/robots.txt)

## Selection

| Lesson ID | Why it was selected |
| --- | --- |
| 641 | Mars Climate Orbiter investigation and interface verification |
| 929 | Effective independent reviews and systems verification |
| 938 | Mars Polar Lander transient-signal test coverage |
| 2536 | MRO HiRISE thermal model and qualification margin |
| 485 | Mars Observer propulsion anomaly and design assurance |
| 4056 | Shuttle fuel-cell electrical power and cooling design |
| 10701 | Deep Impact lost contact and a possible time-tagging issue |
| 625 | Lewis spacecraft safe-mode failure and operational risk |
| 978 | Terra end-to-end communications testing |
| 6856 | Verification of lessons implementation in procedures and training |

## Outputs and pilot results

The [collector](../pipeline/collectors/nasa_llis_collector.py) uses a [selection manifest](../pipeline/collectors/nasa_llis_selection.json) capped at ten entries. Each run creates a new folder under `data/raw/nasa_llis/run-*/` containing the original robots response, HTML shell, JSON payloads, and report. The raw payloads retain the original HTML, links, and source values. The CSV extracts visible text and preserves paragraphs and list items as line breaks. Missing values and explicit source placeholders such as `None` and `N/A` are blank. Topic, directorate, and attachment cells contain JSON lists where populated. The canonical lesson URL and UTC retrieval timestamp are collector provenance. The selection rationale is separate from NASA's lesson content.

The pilot inspected ten lesson responses and extracted ten unique records. The twelve requests included robots and shell checks and took 35.156 seconds. There were no duplicate submissions, request failures, or parsing failures. Three lessons listed four attachments in total. No attachments were downloaded. The [immutable pilot CSV](../data/processed/nasa_llis_pilot.csv) and [pilot quality report](../data/evaluation/nasa_llis_collection_report.json) retain the Milestone 3.3.1 outputs.

From the repository root in PowerShell with Python 3.11.

```powershell
python -m pipeline.collectors.nasa_llis_collector --interval 2
python -m unittest discover -s tests -v
```

The LLIS collector uses the standard library. An alternate manifest can be passed with `--selection`. Manual selection runs have their own CSV and report paths. Successful responses and reports remain in their own archive folders.

## Expanded collection

The public Ember interface submits read-only searches to `POST /llis/lesson/_search`. The bundle supplies `query_string.query`, relevance sort, and `from` and `size` pagination. Its filter builder uses center abbreviations, topic and mission-directorate names, and lesson-date ranges. A live two-hit check confirmed that `hits.hits` contains full public lesson fields in `_source` and that the result envelope reports `hits.total`. The expansion reuses the pilot's parser and takes full records directly from these responses. It leaves the website filters unset and uses [eight configured domain searches](../pipeline/collectors/nasa_llis_searches.json) with bounded pagination. The search endpoint is an implementation detail of the public UI. [NASA LLIS](https://llis.nasa.gov/) · [NASA MIKA collection notes](https://nasa.github.io/mika/data/LLIS.html)

```powershell
python -m pipeline.collectors.nasa_llis_dataset --limit 100 --page-size 15 --interval 2
python -m pipeline.collectors.nasa_llis_dataset --limit 100 --merge-only
python -m unittest discover -s tests -v
```

The limit is total retained IDs, including previously archived lessons. The collector rotates queries as it chooses hits. Each search page is archived with its term, offset, size, and retrieval time. Selected records receive their own committed checkpoint. Rerunning with the same settings can reuse the saved pages and skip IDs already committed. The CSV keeps the original pilot values and the search observations separately in retrieval history. A run interrupted before its page commit may request that page again. Historical raw directories remain separate and are ignored by Git.

The classifier looks for literal configured terms in the subject, abstract, topics, and narrative. A domain cue in the first group or two distinct cues from the same domain in narrative marks a record relevant. Records with sparse evidence remain uncertain. An explicit off-topic subject cue with no domain match marks a record irrelevant. The `relevance` column and report review IDs allow these groups to be filtered, and all are retained for review. Domains can overlap. Search terms record provenance and have no role in the classification decision. These labels are heuristic and do not validate engineering meaning or establish mission associations.

The [consolidated CSV](../data/processed/nasa_llis_lessons.csv) and [expanded quality report](../data/evaluation/nasa_llis_consolidated_report.json) are separate from the original pilot artifacts. Search-hit counts include unused hits from the final fetched page. Per-run counts show newly committed lessons and reused pages. A lower target does not remove previously archived lessons.

The public search route can include a hit with an explicit use restriction. The collector excludes such hits from the consolidated CSV and replaces the entire hit with a withheld marker before archiving that response. Unrestricted pages retain the original response bytes. The report counts withheld hits separately from duplicates and parsing errors. Access denials and exhausted throttling retries still stop collection.

The live expansion reached 100 unique lessons. The first attempt committed one new lesson and stopped at a use restriction. The resumed run reused one search page, kept the 11 archived lessons, and added 89. The eight usable pages contained 120 hits, 112 unique public IDs, seven duplicate hits, and one withheld hit. The classifier marked 91 lessons relevant and nine uncertain. No lesson was classified as clearly irrelevant. Total recorded collection time was 33.890 seconds.
