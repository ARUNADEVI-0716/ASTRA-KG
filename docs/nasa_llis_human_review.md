# NASA LLIS human review

The review CLI reads the frozen 100-lesson CSV and the 23 candidates in the knowledge JSONL. It validates lesson identity, source URL and field, character offsets, exact span text, unique candidate IDs, extraction method, and extraction status. A valid reference confirms that a candidate can be traced to the archived lesson text. Human review determines whether the original LLIS source supports the claim in context.

The [review results](../data/evaluation/nasa_llis_review_results.csv) join candidate details, validation issues, and the latest applicable human decision. The [decision log](../data/evaluation/nasa_llis_review_decisions.csv) preserves each event. The original [extraction queue](../data/evaluation/nasa_llis_knowledge_review.csv) remains available as a snapshot. The [validation report](../data/evaluation/nasa_llis_evidence_validation_report.json) separates automated results from human review counts.

## PowerShell workflow

Run from the repository root using Python 3.11. Assign a candidate ID from the list to `$candidate`.

```powershell
python -m pipeline.intelligence.lesson_review list
python -m pipeline.intelligence.lesson_review inspect $candidate
```

Inspect shows the complete source field, exact excerpt, offsets, validation issues, and lesson URL. Open the original LLIS page and check the claim in context. Offsets are zero-based with an exclusive end and refer to the consolidated CSV text. Supply your own comments, rejection reason, or additional evidence notes as appropriate.

```powershell
python -m pipeline.intelligence.lesson_review decide $candidate verified --source-checked --comments $comments
python -m pipeline.intelligence.lesson_review decide $candidate rejected --reason $reason
python -m pipeline.intelligence.lesson_review decide $candidate needs_more_evidence --notes $notes
python -m pipeline.intelligence.lesson_review reopen $candidate --comments $comments
python -m pipeline.intelligence.lesson_review export
```

A new candidate starts as `pending_review`. Reopening adds a pending event and preserves earlier decisions. Verification requires a valid evidence reference and the reviewer's explicit `--source-checked` attestation. Decisions are bound to a fingerprint of the candidate. If the evidence changes or fails validation, a stored verification no longer applies. The CLI records UTC time by default and accepts `--timestamp` with an explicit offset. The review completion percentage counts verified and rejected candidates as complete.

Initial export validated 23 references. All 23 candidates await human review, and the decision log is empty.
