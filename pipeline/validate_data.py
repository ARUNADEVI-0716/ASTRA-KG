"""Validate the ASTRA-KG CSV dataset and write a JSON quality report."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = PROJECT_ROOT / "data" / "processed"
DEFAULT_REPORT = PROJECT_ROOT / "data" / "evaluation" / "validation_report.json"

COLUMNS = {
    "missions": "mission_id name agency destination type outcome source_ids",
    "failures": "failure_id mission_id mechanism subsystem source_id certainty",
    "lessons": "lesson_id failure_id lesson verification_task source_id review_status",
    "sources": "source_id publisher title url",
    "relationships": "subject_id predicate object_id source_id review_status",
}
PRIMARY_KEYS = {
    "missions": "mission_id",
    "failures": "failure_id",
    "lessons": "lesson_id",
    "sources": "source_id",
}
EVIDENCE = {
    "missions": "source_ids",
    "failures": "source_id",
    "lessons": "source_id",
    "relationships": "source_id",
}
CATEGORIES = {
    "missions": {"outcome": {"Failed", "Partial success", "Objectives achieved", "Landing failed"}},
    "failures": {"certainty": {"confirmed root cause", "documented mechanism"}},
    "lessons": {"review_status": {"derived; review required"}},
    "relationships": {"review_status": {"source supported", "derived"}},
}
ENDPOINTS = {
    "FOLLOWS_ON_FROM": ("missions", "missions", None),
    "EXPERIENCED": ("missions", "failures", "mission_id"),
    "SUGGESTS_LESSON": ("failures", "lessons", "failure_id"),
}


def _issue(issues, severity, code, table, message, row=None, column=None):
    issues.append({
        "severity": severity, "code": code, "file": f"{table}.csv",
        "row": row, "column": column, "message": message,
    })


def _read_table(path, table, columns, summary, issues):
    rows = []
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            missing = [column for column in columns if column not in header]
            if missing or len(header) != len(set(header)) or "" in header:
                _issue(issues, "error", "invalid_header", table,
                       f"Missing required columns: {missing}. Headers must be nonempty and unique.", 1)
                return []
            for cells in reader:
                if not cells:
                    continue
                summary["record_count"] += 1
                if len(cells) != len(header):
                    summary["malformed_rows"] += 1
                    _issue(issues, "error", "invalid_row_width", table,
                           f"Expected {len(header)} fields, found {len(cells)}.", reader.line_num)
                    continue
                rows.append((reader.line_num, dict(zip(header, map(str.strip, cells)))))
            summary["read_status"] = "complete" if not summary["malformed_rows"] else "partial"
            return rows
    except (OSError, UnicodeError, csv.Error) as exc:
        code = "missing_file" if isinstance(exc, FileNotFoundError) else "unreadable_csv"
        _issue(issues, "error", code, table, str(exc).replace(str(path), path.name))
        if summary["record_count"]:
            summary["read_status"] = "partial"
        return rows


def _valid_url(value):
    try:
        parts = urlsplit(value)
        return (parts.scheme in {"http", "https"} and bool(parts.hostname)
                and not any(char.isspace() for char in value)
                and (parts.port is None or parts.port > 0))
    except ValueError:
        return False


def validate_dataset(data_dir=DEFAULT_DATA):
    """Return a JSON-serializable report without modifying input files."""
    issues = []
    summaries = {}
    rows_by_table = {}
    indexes = {table: {} for table in PRIMARY_KEYS}

    for table, field_names in COLUMNS.items():
        columns = field_names.split()
        summary = summaries[table] = {
            "read_status": "unavailable", "record_count": 0, "malformed_rows": 0,
            "missing_values": dict.fromkeys(columns, 0),
            "duplicate_records": 0, "duplicate_primary_ids": 0,
        }
        rows = rows_by_table[table] = _read_table(
            Path(data_dir) / f"{table}.csv", table, columns, summary, issues)
        optional = {EVIDENCE[table]} if table in EVIDENCE else set()
        if table == "lessons":
            optional.add("verification_task")
        seen = set()
        primary_key = PRIMARY_KEYS.get(table)
        for line, row in rows:
            for column in columns:
                if not row[column]:
                    summary["missing_values"][column] += 1
                    if column not in optional:
                        _issue(issues, "error", "missing_value", table,
                               "Mandatory value is blank.", line, column)
            record = tuple(row.values())
            if record in seen:
                summary["duplicate_records"] += 1
                _issue(issues, "error", "duplicate_record", table, "Repeated record.", line)
            seen.add(record)
            if primary_key and row[primary_key]:
                value = row[primary_key]
                matches = indexes[table].setdefault(value, [])
                if matches:
                    summary["duplicate_primary_ids"] += 1
                    _issue(issues, "error", "duplicate_primary_id", table,
                           f"ID {value!r} was first seen on line {matches[0][0]}.", line, primary_key)
                matches.append((line, row))

            for column, allowed in CATEGORIES.get(table, {}).items():
                if row[column] and row[column] not in allowed:
                    _issue(issues, "error", "invalid_category", table,
                           f"Unexpected value {row[column]!r}. Expected one of {sorted(allowed)}.",
                           line, column)
            if table == "sources" and row["url"] and not _valid_url(row["url"]):
                _issue(issues, "error", "invalid_url", table, "Expected an HTTP(S) URL.", line, "url")

    references = defaultdict(Counter)
    used_sources = set()

    def check_reference(table, line, column, value, target, kind):
        counts = references[kind]
        if not value:
            counts["missing"] += 1
            return None
        matches = indexes[target].get(value, [])
        if len(matches) > 1:
            counts["invalid"] += 1
            _issue(issues, "error", "ambiguous_reference", table,
                   f"{value!r} identifies multiple records in {target}.csv.", line, column)
        elif summaries[target]["read_status"] != "complete":
            counts["unchecked"] += 1
        elif not matches:
            counts["invalid"] += 1
            _issue(issues, "error", f"invalid_{kind}", table,
                   f"{value!r} does not exist in {target}.csv.", line, column)
        else:
            counts["valid"] += 1
            return matches[0][1]
        return None

    for table, column, target in (("failures", "mission_id", "missions"),
                                  ("lessons", "failure_id", "failures")):
        for line, row in rows_by_table[table]:
            check_reference(table, line, column, row[column], target, "foreign_key")

    for table, column in EVIDENCE.items():
        for line, row in rows_by_table[table]:
            value = row[column]
            if not value:
                references["source_reference"]["missing"] += 1
                _issue(issues, "warning", "missing_evidence", table,
                       "No source reference was supplied.", line, column)
                continue
            values = value.split(";") if column == "source_ids" else [value]
            for source_id in map(str.strip, values):
                if not source_id:
                    references["source_reference"]["invalid"] += 1
                    _issue(issues, "error", "invalid_source_reference", table,
                           "Source list contains an empty identifier.", line, column)
                elif check_reference(table, line, column, source_id, "sources", "source_reference"):
                    used_sources.add(source_id)

    for line, row in rows_by_table["relationships"]:
        predicate = row["predicate"]
        if predicate not in ENDPOINTS:
            if predicate:
                _issue(issues, "error", "invalid_category", "relationships",
                       f"Unknown predicate {predicate!r}.", line, "predicate")
            for column in ("subject_id", "object_id"):
                status = "unchecked" if row[column] else "missing"
                references["relationship_endpoint"][status] += 1
            continue
        subject_table, object_table, parent_key = ENDPOINTS[predicate]
        subject = check_reference("relationships", line, "subject_id", row["subject_id"],
                                  subject_table, "relationship_endpoint")
        obj = check_reference("relationships", line, "object_id", row["object_id"],
                              object_table, "relationship_endpoint")
        if subject and obj and parent_key and obj[parent_key] != row["subject_id"]:
            _issue(issues, "error", "relationship_foreign_key_mismatch", "relationships",
                   f"Subject disagrees with {object_table}.csv {parent_key}.", line, "subject_id")

    if all(summaries[table]["read_status"] == "complete" for table in (*EVIDENCE, "sources")):
        for source_id, matches in indexes["sources"].items():
            if source_id not in used_sources and len(matches) == 1:
                _issue(issues, "warning", "unreferenced_source", "sources",
                       f"{source_id!r} is listed without any resolved incoming source reference.",
                       matches[0][0], "source_id")

    errors = sum(issue["severity"] == "error" for issue in issues)
    warnings = len(issues) - errors
    return {
        "status": "failed" if errors else "passed_with_warnings" if warnings else "passed",
        "error_count": errors,
        "warning_count": warnings,
        "total_records": sum(summary["record_count"] for summary in summaries.values()),
        "files": {f"{table}.csv": summary for table, summary in summaries.items()},
        "reference_integrity": {
            kind: {status: references[kind][status]
                   for status in ("valid", "invalid", "missing", "unchecked")}
            for kind in ("foreign_key", "source_reference", "relationship_endpoint")
        },
        "issues": issues,
    }


def main(argv=None):
    """Run validation and return an exit code suitable for automation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)
    report_path = (PROJECT_ROOT / args.report).resolve()
    data_dir = PROJECT_ROOT / args.data_dir
    if report_path.suffix.lower() != ".json":
        parser.error("the report path must have a .json extension")
    for folder in (data_dir, DEFAULT_DATA):
        for table in COLUMNS:
            source_path = folder / f"{table}.csv"
            if (report_path == source_path.resolve()
                    or (report_path.exists() and source_path.exists()
                        and report_path.samefile(source_path))):
                parser.error("the report path must not refer to an input CSV")
    report = validate_dataset(data_dir)
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"Could not write validation report: {exc}\n")
    warning_count = report["warning_count"]
    warning_label = "warning" if warning_count == 1 else "warnings"
    print(f"{report['status']}: {report['total_records']} records, "
          f"{report['error_count']} errors, {warning_count} {warning_label}. "
          f"Report: {report_path}")
    return int(report["error_count"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
