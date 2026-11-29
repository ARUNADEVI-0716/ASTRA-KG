# Seed dataset validation report

**Result — passed with warnings.** The Milestone 2 run completed with exit code 0, zero critical errors, and one warning across 26 records. See the [machine-readable report](../data/evaluation/validation_report.json).

| File | Records | Missing values | Duplicate records | Duplicate primary IDs |
| --- | ---: | ---: | ---: | ---: |
| `missions.csv` | 4 | 0 | 0 | 0 |
| `failures.csv` | 3 | 0 | 0 | 0 |
| `lessons.csv` | 4 | 0 | 0 | 0 |
| `sources.csv` | 7 | 0 | 0 | 0 |
| `relationships.csv` | 8 | 0 | 0 | Not applicable |

All 7 mission and failure foreign keys, 21 individual source references, and 16 relationship endpoints resolved. The relationships with corresponding foreign keys agreed with those keys.

The sole warning was source `S06` on line 7 of `sources.csv`. The catalog lists the ISRO annual report, and no mission, failure, lesson, or relationship cites it. The entry was preserved.

## Validation scope

Critical errors include missing or unreadable CSVs, invalid headers or row widths, blank mandatory fields, duplicate records and primary IDs, invalid categorical values or URL syntax, and invalid, ambiguous, or inconsistent references. Blank evidence fields and unreferenced catalog entries are warnings. A blank optional verification task is counted as a missing value and has no effect on status. An unavailable or partial target table leaves otherwise unresolvable references unchecked.

The JSON report includes per-file counts and read status, reference totals, and issue locations. Missing-value counts cover structurally readable rows. Reference totals count individual identifiers and endpoints. The validator uses the prototype's observed categorical vocabulary, which can be extended as the schema changes.

The five original CSVs had identical SHA-256 hashes before and after validation. All nine unit tests passed using temporary CSV fixtures on Python 3.11.9. Validation covers structure and internal consistency. Source accessibility, factual accuracy, and the suitability of derived recommendations require separate review.
