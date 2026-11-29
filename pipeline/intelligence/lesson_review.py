"""Validate LLIS evidence and manage an append-only human review log."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from ..collectors._common import ROOT, dataset_lock, write_json
from .evidence_validator import load_validation
from .lesson_extractor import STATUSES, write_csv


EVALUATION = ROOT / "data" / "evaluation"
DECISIONS = EVALUATION / "nasa_llis_review_decisions.csv"
EXPORT = EVALUATION / "nasa_llis_review_results.csv"
REPORT = EVALUATION / "nasa_llis_evidence_validation_report.json"
DECISION_FIELDS = (
    "evidence_id", "evidence_fingerprint", "reviewer_decision", "reviewer_comments",
    "rejection_reason", "additional_evidence_notes", "review_timestamp", "source_checked",
)
EXPORT_FIELDS = (
    "evidence_id", "lesson_id", "lesson_subject", "candidate_type", "exact_extracted_claim",
    "source_field", "supporting_text", "start", "end", "source_url", "extraction_method",
    "rule_match", "source_assertion", "extraction_verification_status", "verification_status",
    "validation_issues", "reviewer_decision", "reviewer_comments", "rejection_reason",
    "additional_evidence_notes", "review_timestamp", "source_checked",
)


def fingerprint(candidate):
    stable = {key: value for key, value in candidate.items()
              if key not in {"verification_status", "review_note"}}
    return sha256(json.dumps(stable, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def timestamp(value=None):
    parsed = datetime.fromisoformat(value) if value else datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        raise ValueError("Review timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def read_log(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if tuple(reader.fieldnames or ()) != DECISION_FIELDS:
            raise ValueError("Unexpected review decision CSV header")
        events = list(reader)
    prior = {}
    for event in events:
        key = event["evidence_id"]
        status = event["reviewer_decision"]
        if (None in event or any(value is None for value in event.values())
                or not key or not event["review_timestamp"] or status not in STATUSES
                or event["source_checked"] not in {"yes", "no"}
                or (status == "verified" and event["source_checked"] != "yes")):
            raise ValueError(f"Invalid review event for {key!r}")
        instant = timestamp(event["review_timestamp"])
        if key in prior and instant < prior[key]:
            raise ValueError(f"Out-of-order review event for {key}")
        prior[key] = instant
    return events


def get_candidate(results, key):
    matches = [result for result in results if result["candidate"]["evidence_id"] == key]
    if len(matches) != 1:
        raise ValueError(f"Expected one candidate for {key!r}, found {len(matches)}")
    return matches[0]


def record_decision(results, key, status, *, path=DECISIONS, comments="", reason="", notes="",
                    reviewed_at=None, source_checked=False, reopen=False):
    result = get_candidate(results, key)
    if reopen and status != "pending_review":
        raise ValueError("Reopening requires pending_review")
    if status not in STATUSES:
        raise ValueError("Invalid human review status")
    if status == "verified" and (result["validation_issues"] or not source_checked):
        raise ValueError("Verification requires valid evidence and an explicit source check")
    event = {
        "evidence_id": key, "evidence_fingerprint": fingerprint(result["candidate"]),
        "reviewer_decision": status, "reviewer_comments": comments, "rejection_reason": reason,
        "additional_evidence_notes": notes, "review_timestamp": timestamp(reviewed_at),
        "source_checked": "yes" if source_checked else "no",
    }
    with dataset_lock(path.parent, name="LLIS review decision"):
        events = read_log(path)
        previous = next((old for old in reversed(events) if old["evidence_id"] == key), None)
        if reopen and (previous is None or previous["reviewer_decision"] == "pending_review"):
            raise ValueError("Only a previously reviewed candidate can be reopened")
        if previous and event["review_timestamp"] < timestamp(previous["review_timestamp"]):
            raise ValueError("Review timestamp precedes the previous decision")
        write_csv(path, DECISION_FIELDS, [*events, event])
    return event


def review_rows(results, events):
    latest = {event["evidence_id"]: event for event in events}
    for result in results:
        candidate = result["candidate"]
        decision = latest.get(candidate["evidence_id"])
        active = decision if decision and decision["evidence_fingerprint"] == fingerprint(candidate) else {}
        status = active.get("reviewer_decision", "pending_review")
        if status == "verified" and result["validation_issues"]:
            status = "pending_review"
        yield {
            key: candidate.get(key, "") for key in EXPORT_FIELDS
        } | {
            "exact_extracted_claim": candidate["supporting_text"],
            "extraction_verification_status": candidate["verification_status"],
            "verification_status": status,
            "validation_issues": "; ".join(result["validation_issues"]),
        } | {key: active.get(key, "") for key in DECISION_FIELDS[2:]}


def export_review(results, events, output=EXPORT, report_path=REPORT):
    rows = list(review_rows(results, events))
    issues = Counter(code for result in results for code in result["validation_issues"])
    statuses = Counter(row["verification_status"] for row in rows)
    done = statuses["verified"] + statuses["rejected"]
    report = {
        "total_candidates": len(rows),
        "automated_validation": {
            "valid_evidence_references": sum(not r["validation_issues"] for r in results),
            "invalid_evidence_references": sum(bool(r["validation_issues"]) for r in results),
            "missing_source_fields": issues["missing_source_field"],
            "invalid_character_offsets": issues["invalid_offsets"],
            "duplicate_candidate_ids": len({r["candidate"]["evidence_id"] for r in results
                                            if "duplicate_candidate_id" in r["validation_issues"]}),
            "issue_counts": dict(issues),
            "invalid_candidates": [{"evidence_id": r["candidate"]["evidence_id"],
                                    "issues": r["validation_issues"]}
                                   for r in results if r["validation_issues"]],
        },
        "human_review": {
            **{status: statuses[status] for status in sorted(STATUSES)},
            "review_completion_percent": round(100 * done / len(rows), 2) if rows else None,
            "decision_events": len(events),
        },
    }
    write_csv(output, EXPORT_FIELDS, rows)
    write_json(report_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions", type=Path, default=DECISIONS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list candidates awaiting review")
    inspect = commands.add_parser("inspect", help="show candidate and complete original source field")
    inspect.add_argument("evidence_id")
    for name in ("decide", "reopen"):
        command = commands.add_parser(name)
        command.add_argument("evidence_id")
        command.add_argument("--comments", default="")
        command.add_argument("--timestamp")
        if name == "decide":
            command.add_argument("status", choices=sorted(STATUSES))
            command.add_argument("--reason", default="")
            command.add_argument("--notes", default="")
            command.add_argument("--source-checked", action="store_true")
    commands.add_parser("export", help="write combined review CSV and validation report")
    args = parser.parse_args(argv)
    try:
        results = load_validation()
        if args.command in {"decide", "reopen"}:
            event = record_decision(
                results, args.evidence_id, getattr(args, "status", "pending_review"),
                path=args.decisions, comments=args.comments, reviewed_at=args.timestamp,
                reason=getattr(args, "reason", ""), notes=getattr(args, "notes", ""),
                source_checked=getattr(args, "source_checked", False), reopen=args.command == "reopen",
            )
            print(event["reviewer_decision"], event["review_timestamp"])
            return 0
        events = read_log(args.decisions)
        if args.command == "export":
            report = export_review(results, events)
            print(f"{report['total_candidates']} candidates exported to {EXPORT}")
            return int(bool(report["automated_validation"]["invalid_evidence_references"]))
        rows = list(review_rows(results, events))
        if args.command == "list":
            for row in rows:
                if row["verification_status"] in {"pending_review", "needs_more_evidence"}:
                    print(row["evidence_id"], row["lesson_id"], row["candidate_type"],
                          row["verification_status"], ascii(row["lesson_subject"]))
        else:
            selected = get_candidate(results, args.evidence_id)
            row = next(row for row in rows if row["evidence_id"] == args.evidence_id)
            print(json.dumps({**selected, "review": row}, indent=2))
        return 0
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(1, f"LLIS review error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
