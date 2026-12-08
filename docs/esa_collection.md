# ESA mission collection

The pilot collects public mission metadata from three official ESA catalogs and a bounded set of detail and press pages. The private pilot selected 25 mission identities. The public default configuration selects three catalog entries and contains no press-text rules. The collector accepts at most 30.

| Source | Structure and limits |
| --- | --- |
| [Science Mission Navigator](https://www.esa.int/articles/about-us/directorates/science/mission-navigator) | Static HTML table organized by science category and program stage. Years in the implementation section represent plans. Some table links are placeholders. |
| [ESOC past, current and future missions](https://www.esa.int/articles/about-us/directorates/operations/esoc-past-current-and-future-missions) | Static current and future tables plus a past-mission listing. The current table sometimes groups multiple spacecraft. Group dates are left out of individual records unless individually supported. |
| [ESOC mission history](https://www.esa.int/articles/about-us/directorates/operations/esoc-mission-history) | Static chronological table with dates, purpose and notes. Some rows document events such as spacecraft separation. ESA explicitly excludes several failed launches from this table. |

The catalogs can be read directly without JavaScript or pagination. Detail and press pages provide additional facts, including documented unsuccessful launches and the Schiaparelli landing outcome. The route list and source-specific matching rules are in `pipeline/collectors/esa_sources.json`. The collector uses public HTTPS on ESA's main host, checks the current [robots.txt](https://www.esa.int/robots.txt) and uses the shared HTTP client's timeout, bounded retries and two-second default request spacing. It fetches the configured pages only.

ESA's terms cover copyright and allow personal or non-commercial downloading of site content subject to their conditions. Keep original HTML in the Git-ignored local archives and consult ESA before redistribution or other reuse. The CSV contains selected factual metadata and brief source-backed summaries. [ESA terms and conditions](https://www.esa.int/terms-and-conditions/)

## Record semantics

- Each ID uses an `esa-` prefix and a stable, project-assigned slug. Exact source aliases resolve to that slug. Mission components with distinct identities, such as Schiaparelli and the Trace Gas Orbiter, have separate records.
- Dates retain their documented precision. A compatible full date supersedes a year. Contradictory dates and other conflicting values remain in `source_observations` and the report. Plans remain in observations after an actual launch is reported.
- Operational status and outcome are separate. Completion never implies success. Agency roles require explicit supporting language. Blank optional fields indicate that the configured sources or rules did not establish a value.
- Every observation carries its ESA URL, retrieval timestamp, archive path and extraction locator. Category labels reflect the catalogs' own taxonomies.

## Run

```powershell
python -m pipeline.collectors.esa_collector
python -m unittest discover -s tests
```

The current metadata and report are written to `data/processed/esa_missions.csv` and `data/evaluation/esa_collection_report.json`. Each run has its own original responses and report in `data/raw/esa/run-*/`. A run reports missing missions, unexpected source wording and request failures separately from field completeness.
