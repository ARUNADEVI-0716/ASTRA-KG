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

The pilot inspected ten lesson responses and extracted ten unique records. The twelve requests included robots and shell checks and took 35.156 seconds. There were no duplicate submissions, request failures, or parsing failures. Three lessons listed four attachments in total. No attachments were downloaded. The [CSV](../data/processed/nasa_llis_lessons.csv) and [quality report](../data/evaluation/nasa_llis_collection_report.json) are separate from the Wikidata, NTRS and curated seed datasets.

From the repository root in PowerShell with Python 3.11.

```powershell
python -m pipeline.collectors.nasa_llis_collector --interval 2
python -m unittest discover -s tests -v
```

The LLIS collector uses the standard library. An alternate manifest can be passed with `--selection`. The latest quality report is refreshed with each run. Successful responses and reports from earlier runs remain in their own archive folders.
