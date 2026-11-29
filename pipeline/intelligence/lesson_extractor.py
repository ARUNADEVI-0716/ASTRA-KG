"""Map official LLIS fields and propose explicitly source-linked claims."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from ..collectors._common import ROOT, atomic_output, utc_timestamp, write_json
from ..collectors.nasa_llis_collector import ORIGIN


DATA = ROOT / "data" / "processed"
INPUT = DATA / "nasa_llis_lessons.csv"
OUTPUT = DATA / "nasa_llis_knowledge"
REPORT = ROOT / "data" / "evaluation" / "nasa_llis_extraction_report.json"
REVIEW = ROOT / "data" / "evaluation" / "nasa_llis_knowledge_review.csv"
DIRECT = {
    "lesson_subject": "subject", "driving_event": "driving_event",
    "lesson_learned": "lesson_learned", "recommendations": "recommendations",
    "applicable_program_or_mission": "program_relation",
}
NARRATIVE = ("abstract", "driving_event", "lesson_learned")
RULES = {name: re.compile(pattern, re.I) for name, pattern in {
    "problem_or_failure": r"\b(?:failed to|failure occurred|malfunctioned|was lost|loss of contact)\b",
    "root_cause": (r"\b(?:root causes?(?:(?: of| for) [^.!?:\n]{1,100}?)?"
                   r" (?:was|were|is|are)\b|root cause\s*:|failure was caused by\b|"
                   r"(?:probable|possible|likely) root cause\b)"),
    "contributing_factors": r"\b(?:contributing factors? (?:was|were|is|are)|contributed to (?:the |this )?(?:failure|loss|anomaly))\b",
    "consequences": (r"\b(?:resulted in (?:the )?loss|mission was (?:aborted|terminated)|"
                     r"led to (?:the )?loss|consequence was|resulted in (?:\w+[ -]){0,5}"
                     r"(?:delay|damage|cost increase))\b"),
    "corrective_actions": r"\b(?:corrective actions? (?:was|were) (?:taken|implemented)|was (?:redesigned|replaced|modified) to (?:prevent|correct|eliminate))\b",
    "applicable_subsystem": r"\b(?:affected subsystem (?:was|is)|failure occurred in the (?:\w+ ){0,4}subsystem)\b",
}.items()}
UNCERTAIN = re.compile(
    r"\b(?:may|might|could|possible|possibly|probable|probably|likely|suspected|believed|"
    r"potential|hypothes\w*|uncertain|not known|not determined|not identified|unknown)\b", re.I
)
NEGATED_CAUSE = re.compile(
    r"\b(?:no (?:single |definitive )?root cause|root cause(?:(?: of| for) [^.!?:\n]{1,100}?)?"
    r" (?:was|is) not|"
    r"(?:not|never) (?:the )?root cause|failure was not caused by)\b", re.I
)
BOUNDARY = re.compile(r"\n+|(?<=[.!?])\s+(?=[A-Z(“\"])", re.M)
STATUSES = {"pending_review", "verified", "rejected", "needs_more_evidence"}
REVIEW_FIELDS = ("evidence_id", "lesson_id", "source_url", "knowledge_field", "source_field",
                 "supporting_text", "source_context", "start", "end", "rule_match",
                 "source_assertion", "verification_status", "review_note")


def evidence(lesson_id, url, field, source, value, start, *, rule=None, assertion=None):
    end = start + len(value)
    key = json.dumps([lesson_id, field, source, start, value], ensure_ascii=False)
    return {
        "evidence_id": "llis-" + sha256(key.encode()).hexdigest()[:24],
        "lesson_id": lesson_id, "source_url": url, "knowledge_field": field,
        "source_field": source, "supporting_text": value, "start": start, "end": end,
        "text_representation": "exact_consolidated_field_span",
        "extraction_method": "literal_rule" if rule else "official_field_mapping",
        "source_assertion": assertion or "official_field",
        "rule_match": rule, "verification_status": "pending_review" if rule else "source_attributed",
        "review_note": "",
    }


def text_spans(text):
    start = 0
    for boundary in [*BOUNDARY.finditer(text), None]:
        stop = boundary.start() if boundary else len(text)
        fragment = text[start:stop]
        value = fragment.strip()
        if value:
            yield start + len(fragment) - len(fragment.lstrip()), value
        if boundary:
            start = boundary.end()


def extract_lesson(row):
    lesson_id = row["lesson_id"]
    url = row["original_lesson_url"]
    if not re.fullmatch(r"[1-9][0-9]*", lesson_id) or url != f"{ORIGIN}/lesson/{lesson_id}":
        raise ValueError(f"Invalid LLIS ID or source URL for {lesson_id!r}")
    if not row["subject"].strip():
        raise ValueError(f"Lesson {lesson_id} lacks a subject")
    record = {"lesson_id": lesson_id, "source_url": url}
    record.update({field: row[source] or None for field, source in DIRECT.items()})
    record.update({field: [] for field in RULES})
    record.update({
        "engineering_domains": json.loads(row["engineering_domains"] or "[]"),
        "classification_method": row["classification_method"] or None,
        "classification_rationale": json.loads(row["classification_rationale"] or "{}"),
        "inferred_information": [],
    })
    record["official_evidence"] = [
        evidence(lesson_id, url, field, source, row[source], 0)
        for field, source in DIRECT.items() if row[source]
    ]
    seen = set()
    withheld = Counter()
    for source in NARRATIVE:
        for start, value in text_spans(row[source]):
            if not 25 <= len(value) <= 750:
                continue
            for field, rule in RULES.items():
                match = rule.search(value)
                if not match:
                    continue
                if field == "root_cause" and NEGATED_CAUSE.search(value):
                    withheld[field] += 1
                    continue
                if (field, value) in seen:
                    continue
                seen.add((field, value))
                assertion = ("hedged_language" if UNCERTAIN.search(value) else
                             "explicit_cause_wording" if field == "root_cause" else "rule_match")
                record[field].append(evidence(lesson_id, url, field, source, value, start,
                                              rule=match[0], assertion=assertion))
    record["missing_fields"] = [field for field in (*DIRECT, *RULES, "engineering_domains")
                                if not record[field]]
    return record, withheld


def load_decisions(path):
    if path is None:
        return {}
    decisions = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key, status = row["evidence_id"], row["verification_status"]
            if not key or key in decisions or status not in STATUSES:
                raise ValueError(f"Invalid or duplicate review decision for {key!r}")
            decisions[key] = status, row.get("review_note", "")
    return decisions


def write_csv(path, fields, rows):
    with atomic_output(path) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(source=INPUT, output=OUTPUT, report_path=REPORT, review_path=REVIEW, decisions_path=None):
    decisions = load_decisions(decisions_path)
    records = []
    review = []
    source_rows = {}
    duplicates = 0
    withheld = Counter()
    applied = set()
    with source.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            lesson_id = row["lesson_id"]
            if lesson_id in source_rows:
                if row != source_rows[lesson_id]:
                    raise ValueError(f"Conflicting duplicate lesson {lesson_id}")
                duplicates += 1
                continue
            source_rows[lesson_id] = row
            record, excluded = extract_lesson(row)
            withheld.update(excluded)
            records.append(record)
            for field in RULES:
                for candidate in record[field]:
                    key = candidate["evidence_id"]
                    if key in decisions:
                        candidate["verification_status"], candidate["review_note"] = decisions[key]
                        applied.add(key)
                    original = row[candidate["source_field"]]
                    context = original[max(0, candidate["start"] - 140):candidate["end"] + 140]
                    review.append({key: candidate[key] for key in REVIEW_FIELDS
                                   if key != "source_context"} | {"source_context": context})
    if unknown := decisions.keys() - applied:
        raise ValueError(f"Review IDs did not match current evidence: {sorted(unknown)}")

    fields = ("lesson_id", "source_url", *DIRECT, *RULES, "engineering_domains",
              "classification_method", "classification_rationale", "official_evidence",
              "inferred_information", "missing_fields")
    coverage = dict(Counter(field for record in records for field in fields if record[field]))
    missing = Counter(field for record in records for field in record["missing_fields"])
    statuses = Counter(item["verification_status"] for item in review)
    awaiting = {"pending_review", "needs_more_evidence"}
    report = {
        "generated_at": utc_timestamp(), "lessons_processed": len(records) + duplicates,
        "successfully_processed": len(records), "duplicate_knowledge_records": duplicates,
        "records_with_explicit_root_cause_wording": sum(
            any(e["source_assertion"] == "explicit_cause_wording" for e in r["root_cause"])
            for r in records),
        "records_with_candidate_root_causes": coverage.get("root_cause", 0),
        "field_record_counts": {field: coverage.get(field, 0) for field in fields},
        "missing_field_counts": {field: missing[field] for field in (*DIRECT, *RULES, "engineering_domains")},
        "unsupported_extraction_counts": {
            "negated_cause_matches_withheld": withheld["root_cause"],
            "planned_recommendations_promoted_to_actions": 0,
            "inferred_claims_emitted": 0,
        },
        "candidate_count": len(review), "verification_status_counts": dict(statuses),
        "records_awaiting_human_verification": len({item["lesson_id"] for item in review
                                                    if item["verification_status"] in awaiting}),
    }
    for path in (output, report_path, review_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(output.with_suffix(".jsonl")) as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_csv(output.with_suffix(".csv"), fields, (
        {field: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
         for field, value in record.items()} for record in records
    ))
    write_csv(review_path, REVIEW_FIELDS, review)
    write_json(report_path, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-decisions", type=Path)
    args = parser.parse_args()
    try:
        report = run(decisions_path=args.review_decisions)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(1, f"Could not extract LLIS knowledge: {exc}\n")
    print(f"{report['successfully_processed']} lessons, {report['candidate_count']} candidates.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
