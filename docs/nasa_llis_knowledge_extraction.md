# NASA LLIS structured engineering knowledge

The extractor reads the consolidated LLIS CSV locally. It maps the official subject, driving event, lesson learned, recommendations, and program relation as provided. The program relation is kept as a literal source label. A program label alone does not establish a verified mission association. The extractor also carries over the existing engineering domains, classification method, and matched cues.

## Evidence model

- **Official field mapping** copies the populated field and records the source field and complete text span. Its status is `source_attributed`.
- **Rule extraction** finds bounded spans with explicit wording about problems, causes, contributing factors, consequences, actions, or affected subsystems. Each record carries the exact matched cue and an assertion label. Explicit cause wording remains a review candidate. Hedged wording is flagged and negated cause matches are withheld.
- **Missing and inferred information** remain separate. Missing fields are listed and no inferred claims are emitted. Driving-event text does not automatically imply a failure. Recommendations are kept as recommendations, including cross-references.

Every evidence entry carries the lesson ID, source URL, original CSV field, and zero-based character offsets with an exclusive end. The text is exact relative to the consolidated CSV's visible text. Raw HTML formatting remains in the original LLIS archives. The extractor produces no normalized summaries or page numbers. Exact duplicate input records are collapsed, and conflicting duplicate IDs stop execution.

## Run and review

From the repository root with Python 3.11.

```powershell
python -m pipeline.intelligence.lesson_extractor
python -m unittest discover -s tests -v
```

The [JSONL](../data/processed/nasa_llis_knowledge.jsonl) and [CSV](../data/processed/nasa_llis_knowledge.csv) contain one row per lesson. The [quality report](../data/evaluation/nasa_llis_extraction_report.json) counts records with populated fields, missing fields, withheld matches, and review status. The [review CSV](../data/evaluation/nasa_llis_knowledge_review.csv) provides one row per candidate with the source excerpt, adjacent context, field name, URL, and offsets.

For human review, copy the review CSV to a separate file. Edit `verification_status` and optionally `review_note` while keeping `evidence_id` intact. Allowed statuses are `pending_review`, `verified`, `rejected`, and `needs_more_evidence`. Apply the decisions with the command below, using the path to the edited copy. Duplicate decisions and evidence IDs that no longer match the extraction are rejected. Rejected and uncertain candidates remain in the output with their review status.

```powershell
python -m pipeline.intelligence.lesson_extractor --review-decisions .\llis-review-decisions.csv
```

## Results

All 100 lessons produced records. The offline run found 23 rule matches across 17 lessons and assigned all candidates pending review. Five lessons contained explicit cause wording that matched the rules, and two negated cause matches were withheld. These counts measure rule coverage. They do not measure factual accuracy or the number of actual causes in the source.

Lesson 641 has a cause candidate from the investigation wording in `lesson_learned`. Lesson 2536 retains its explicit Mars Reconnaissance Orbiter program label and its recommendation as official mapped fields. No corrective action or affected-subsystem span met the rules. Relevant source information can appear in other phrasing or span boundaries and may require manual review.
