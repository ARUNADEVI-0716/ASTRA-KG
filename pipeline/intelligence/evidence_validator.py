"""Check LLIS candidate references against the frozen lesson CSV."""

from collections import Counter
import csv
import json

from .lesson_extractor import INPUT, OUTPUT, RULES, STATUSES


def read_candidates(path=OUTPUT.with_suffix(".jsonl")):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            for kind in RULES:
                for candidate in record[kind]:
                    yield {**candidate, "lesson_subject": record["lesson_subject"],
                           "parent_lesson_id": record["lesson_id"], "candidate_type": kind}


def validate(candidates, lessons):
    counts = Counter(candidate.get("evidence_id") for candidate in candidates)
    results = []
    for candidate in candidates:
        issues = []
        key = candidate.get("evidence_id")
        lesson = lessons.get(candidate.get("lesson_id"))
        field = candidate.get("source_field")
        source = None
        if not key:
            issues.append("missing_candidate_id")
        elif counts[key] > 1:
            issues.append("duplicate_candidate_id")
        if lesson is None:
            issues.append("missing_lesson_id")
        else:
            if candidate.get("source_url") != lesson["original_lesson_url"]:
                issues.append("invalid_source_url")
            if candidate.get("lesson_subject") != lesson["subject"]:
                issues.append("lesson_subject_mismatch")
            source = lesson.get(field)
            if not isinstance(source, str):
                issues.append("missing_source_field")
        if (candidate.get("lesson_id") != candidate.get("parent_lesson_id")
                or candidate.get("knowledge_field") != candidate.get("candidate_type")):
            issues.append("candidate_parent_mismatch")
        start, end = candidate.get("start"), candidate.get("end")
        if (type(start) is not int or type(end) is not int or not 0 <= start < end
                or (source is not None and end > len(source))):
            issues.append("invalid_offsets")
        elif source is not None and source[start:end] != candidate.get("supporting_text"):
            issues.append("text_mismatch")
        if candidate.get("extraction_method") != "literal_rule":
            issues.append("invalid_extraction_method")
        if candidate.get("verification_status") not in STATUSES:
            issues.append("invalid_verification_status")
        results.append({"candidate": candidate, "validation_issues": issues,
                        "original_source_field_text": source})
    return results


def load_validation(candidates_path=OUTPUT.with_suffix(".jsonl"), source_path=INPUT):
    lessons = {}
    with source_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, strict=True):
            key = row["lesson_id"]
            if key in lessons:
                raise ValueError(f"Duplicate source lesson {key}")
            lessons[key] = row
    return validate(list(read_candidates(candidates_path)), lessons)
