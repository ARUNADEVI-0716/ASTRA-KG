# M10 real mission graph

The expanded M10 snapshot is built separately from the development export.
It contains **490 nodes and 267 relationships**, including **131 Mission
nodes, 13 LaunchEvents, nine FailureEvents, 129 SourceDocuments, and 160
SourceObservations**. It has 262 factual, three derived, and two candidate
relationships. The candidate relationships preserve one source-supported
date-format finding. No engineering claims or evidence excerpts were copied.

## Sources and publication limits

| Input | Included fields and coverage | Publication basis and exclusions |
| --- | --- | --- |
| Wikidata | 100/100 consolidated rows. Item IDs, available names, participating metadata as collected, date and termination values, item-level links, and retrieval timestamps. Linked launch vehicle IDs can supply factual graph links. | Structured data only. English descriptions, raw history paths, unsupported mission status, and works behind linked URLs are excluded. Unlabelled records use their QID for display. [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) |
| ISRO | 25/25 rows from the launch and spacecraft catalogues. Names, short structured fields, attributed date and status observations, and launch-event records are kept. | ISRO-owned catalogue facts and independently written failure summaries, with page and record attribution. Narrative remarks, copied detail excerpts, and third-party content are excluded. [ISRO copyright policy](https://www.isro.gov.in/Copyright_Policy.html) |
| ESA | 0/25 ESA-site rows redistributed. 15 identities have independently reviewed fields from NASA or CC0 Wikidata. | The ESA CSV serves as an identity crosswalk only. Direct observations, ESA prose, and archive assets stay excluded. [ESA terms](https://www.esa.int/terms-and-conditions/) |
| NASA and NOAA | Government mission facts and independently written summaries of the Mars Climate Orbiter, Mars Global Surveyor, TSS-1R, Schiaparelli, and NOAA-13 events. | No marks, imagery, LLIS prose, NTRS abstracts, PDFs, or copies of third-party work. The graph includes citation links to source material. [NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) � [NOAA guidance](https://oceanservice.noaa.gov/about/faq.html) |

Ten ESA identities lack a reviewed independent replacement in this
snapshot: Sentinel-1C, Sentinel-2A, Sentinel-2B, Sentinel-2C, Envisat,
GOCE, Aeolus, Hera, Cluster I, and CryoSat 1. Independently sourced
coverage varies from name-only records to launch dates, destinations,
and operating agency fields. Gaia appears under two source identities
and remains ambiguous until that crosswalk is verified. No name-only
merge is performed.

Across 160 observations, 123 have launch dates, 108 have launch-vehicle
values, 54 have operating-agency values, and 41 have destinations. These
denominators cover observations, including repeated observations of a
mission. Source values stay scoped to their records. An ISRO listing
and mission detail for Mars Orbiter Mission disagree after normalization
of an ambiguous numeric date. The raw date string is retained, and the
finding remains unresolved as a date-format issue.

The failure subset includes Mars Climate Orbiter, Mars Global Surveyor,
NOAA-13, TSS-1R, Schiaparelli, and the unsuccessful launches of EOS-09,
EOS-03, GSAT-5P, and IRS-1E. The publication snapshot preserves the
confirmed STS-75 and ExoMars 2016 associations for TSS-1R and Schiaparelli.
ISRO payload failure events link to their corresponding launch
representations and are recorded once. Missing causes stay unavailable.
The navigation lesson and verification check are derived proposals. Direct
evidence spans, historical claim decisions, raw archives, and private
observations remain in the development graph.

## Verify the release locally

From the repository root using Python 3.11:

```sh
python -m pipeline.integration.import_public_graph
python -m unittest discover -s tests -p 'test_public_graph*.py'
```

The release artifact contains the exact checksummed, reviewed export. Rebuilding
it requires the local development graph and ISRO/ESA collector outputs, which
are excluded from this checkout. The reusable generator and source projections
remain available for authorized local use. The selected snapshot was validated
against a separate local Neo4j Community 5.26.34 database with a repeat import.

| Feature | Representative result |
| --- | --- |
| Failure patterns | A shared Navigation subsystem groups two independent events: Mars Climate Orbiter loss and Schiaparelli's landing failure. This grouping establishes no shared root cause or recurrence rate. |
| Risk and lesson advisor | Mars Climate Orbiter returns two relevance-ranked cases. |
| Verification checklist | One draft unit-conversion check requires engineering review. |
| Temporal contradictions | Mars Orbiter Mission produces one ambiguous-date-format comparison and retains the unresolved finding. |
| Technology evolution | Chandrayaan-2 and Chandrayaan-3 show documented launch-vehicle use and chronology. Technology lineage remains unestablished. |
| What-if impact | A Navigation scenario returns two historical traces with hypothetical impacts. |
| Evidence uncertainty | Mars Climate Orbiter failure has indirect attribution and no direct excerpt. |
| Deterministic GraphRAG | Mission profile, comparison, and failure questions returned source-bound citations. An evidence follow-up returned a partial answer with citations. A specific unsupported Rosetta budget question abstained. |

## Staging and cutover

See the [M10 staging, cutover and rollback runbook](m10_cutover.md).
