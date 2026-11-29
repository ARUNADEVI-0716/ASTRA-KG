"""Build the consolidated Wikidata dataset and collect missing mission IDs."""

import argparse
from collections import Counter
import csv
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .wikidata_collector import (
    CSV_FIELDS, ENDPOINT, METADATA_FIELDS, RAW_DIR, ROOT, UNSUPPORTED_FIELDS,
    USER_AGENT, SparqlClient, artifact_path, collect_missions, dataset_lock,
    field_completeness, utc_timestamp, write_csv, write_json,
)


EVALUATION = ROOT / "data" / "evaluation"
PILOT_REPORTS = (
    EVALUATION / "wikidata_collection_report.json",
    EVALUATION / "wikidata_query_audit_report.json",
)
DATASET_PATH = ROOT / "data" / "processed" / "wikidata_missions.csv"
QUALITY_PATH = EVALUATION / "wikidata_consolidated_report.json"
LEGACY_FIELDS = set(CSV_FIELDS) - {"parent_astronomical_body", "state_of_use"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_snapshot(path):
    """Read a collector CSV, with explicit support for the pre-audit schema."""
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        columns = reader.fieldnames or []
        if (set(columns) not in (LEGACY_FIELDS, set(CSV_FIELDS))
                or len(columns) != len(set(columns))):
            raise ValueError(f"Unexpected CSV columns in {path}")
        legacy = set(columns) == LEGACY_FIELDS
        for row in reader:
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("Incorrect number of CSV fields")
                qid = row["wikidata_id"]
                url = row["wikidata_source_url"]
                if not re.fullmatch(r"Q[1-9][0-9]*", qid) or url != f"https://www.wikidata.org/wiki/{qid}":
                    raise ValueError("Invalid Wikidata ID or source URL")
                retrieved = datetime.fromisoformat(row["retrieved_at"])
                if retrieved.utcoffset() is None:
                    raise ValueError("Retrieval timestamp requires a timezone")
                metadata = {}
                excluded = 0
                for field in METADATA_FIELDS:
                    values = json.loads(row.get(field) or "[]")
                    if not isinstance(values, list) or any(
                        not isinstance(entry, dict) or not isinstance(entry.get("value"), str)
                        or not entry["value"] or ("label" in entry and
                                                  not isinstance(entry["label"], str))
                        for entry in values
                    ):
                        raise ValueError(f"Invalid metadata array for {field}")
                    # The first pilot used direct P582 and treated P5817 as mission status.
                    if field in UNSUPPORTED_FIELDS or (legacy and field == "end_date"):
                        excluded += len(values)
                        values = []
                    metadata[field] = values
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
            yield retrieved, row, metadata, excluded


def archive_records(raw_dir, pilot_reports):
    """Read archived observations and summarize completed and interrupted runs."""
    historical = {}
    for path in pilot_reports:
        if path.is_file():
            report = read_json(path)
            if report.get("extracted_csv"):
                historical[Path(report["extracted_csv"]).parent.name] = (path, report)
    observations = []
    runs = []
    excluded = 0
    for folder in sorted(raw_dir.glob("run-*")):
        if not folder.is_dir():
            continue
        run_id = folder.name
        start_path = folder / "collection_start.json"
        report_path = folder / "collection_report.json"
        final_csv = folder / "missions.csv"
        if start_path.is_file():
            start = read_json(start_path)
            if report_path.is_file():
                report = read_json(report_path)
            else:
                report = {**start, "status": "interrupted",
                          "failures": [{"stage": "collection", "error": "Run ended before finalization."}]}
            paths = sorted(folder.glob("batch-*.csv"))
        elif final_csv.is_file():
            report_path, report = historical.get(run_id, (None, {"status": "archived"}))
            paths = [final_csv]
        else:
            continue
        if report.get("mode") == "mocked":
            continue
        ids = set()
        rows = 0
        for path in paths:
            for retrieved, row, metadata, skipped in read_snapshot(path):
                ids.add(row["wikidata_id"])
                rows += 1
                excluded += skipped
                observations.append((retrieved, run_id, path, row, metadata))
        runs.append({
            "run_id": run_id, "status": report["status"], "observations": rows,
            "unique_ids": len(ids), "request_attempts": report.get("request_attempts"),
            "requested_limit": report.get("requested_limit"),
            "request_errors": report.get("request_errors", []),
            "duplicate_discovery_occurrences": report.get("duplicate_discovery_occurrences", 0),
            "previously_collected_occurrences_skipped": report.get(
                "previously_collected_occurrences_skipped", 0),
            "report_path": artifact_path(report_path) if report_path and report_path.is_file() else None,
            "failures": report.get("failures", []),
        })
    return observations, runs, excluded


def rebuild_dataset(raw_dir=RAW_DIR, dataset_path=DATASET_PATH, quality_path=QUALITY_PATH,
                    pilot_reports=PILOT_REPORTS):
    """Materialize the consolidated CSV and report from immutable run snapshots."""
    observations, runs, excluded = archive_records(raw_dir, pilot_reports)
    observations.sort(key=lambda obs: (obs[0], obs[1], obs[2].name))
    records = {}
    values = {}
    for _, run_id, path, row, metadata in observations:
        qid = row["wikidata_id"]
        if qid not in records:
            records[qid] = {"wikidata_id": qid, "retrieval_history": []}
            values[qid] = {field: {} for field in METADATA_FIELDS}
        record = records[qid]
        record["wikidata_source_url"] = row["wikidata_source_url"]
        record["retrieved_at"] = row["retrieved_at"]
        record["retrieval_history"].append({
            "run_id": run_id, "retrieved_at": row["retrieved_at"],
            "wikidata_source_url": row["wikidata_source_url"], "snapshot_csv": artifact_path(path),
        })
        for field, entries in metadata.items():
            for entry in entries:
                target = values[qid][field].setdefault(entry["value"], {"value": entry["value"]})
                if entry.get("label"):
                    target["label"] = entry["label"]
    for qid, record in records.items():
        for field, entries in values[qid].items():
            record[field] = [entries[key] for key in sorted(entries)]

    failures = [{"run_id": run["run_id"], **failure}
                for run in runs for failure in run["failures"]]
    report = {
        "generated_at": utc_timestamp(),
        "source_endpoint": ENDPOINT,
        "dataset": artifact_path(dataset_path),
        "unique_ids": len(records),
        "input_observations": len(observations),
        "duplicate_id_occurrences": len(observations) - len(records),
        "ids_with_multiple_observations": sum(
            len(record["retrieval_history"]) > 1 for record in records.values()),
        "output_duplicate_ids": 0,
        "excluded_legacy_or_unsupported_values": excluded,
        "collection_runs": len(runs),
        "runs_by_status": dict(Counter(run["status"] for run in runs)),
        "runs": runs,
        "failures": failures,
        "field_completeness": field_completeness(records, (*CSV_FIELDS, "retrieval_history")),
        "unsupported_fields": UNSUPPORTED_FIELDS,
    }
    dataset_path.parent.mkdir(parents=True, exist_ok=True)
    quality_path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(dataset_path, records, history=True)
    with dataset_path.open("rb") as stream:
        report["dataset_sha256"] = sha256(stream.read()).hexdigest()
    write_json(quality_path, report)
    return set(records), report


def update_dataset(limit, page_size, *, client=None, merge_only=False, raw_dir=RAW_DIR,
                   dataset_path=DATASET_PATH, quality_path=QUALITY_PATH, pilot_reports=PILOT_REPORTS):
    """Resume towards a total unique-ID target using committed metadata batches."""
    if not 1 <= limit <= 100 or not 1 <= page_size <= 50:
        raise ValueError("limit must be 1–100 and page size must be 1–50")
    with dataset_lock(raw_dir):
        paths = raw_dir, dataset_path, quality_path, pilot_reports
        existing, report = rebuild_dataset(*paths)
        if merge_only or len(existing) >= limit:
            return report, 0
        try:
            run = collect_missions(limit - len(existing), page_size, client=client,
                                   raw_dir=raw_dir, previous_ids=existing)
        except KeyboardInterrupt:
            _, report = rebuild_dataset(*paths)
            return report, 130
        _, report = rebuild_dataset(*paths)
        return report, int(run["status"] != "completed" or report["unique_ids"] < limit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100, help="total unique-ID target (1–100)")
    parser.add_argument("--page-size", type=int, default=10, help="maximum entities per batch")
    parser.add_argument("--timeout", type=float, default=25, help="socket timeout in seconds")
    parser.add_argument("--retries", type=int, default=2, help="retries per request (0–4)")
    parser.add_argument("--interval", type=float, default=2, help="seconds between requests (minimum 1)")
    parser.add_argument("--merge-only", action="store_true", help="rebuild from the archive without requests")
    args = parser.parse_args(argv)
    if args.interval < 1:
        parser.error("--interval must be at least one second")
    contact = os.environ.get("WIKIDATA_CONTACT", "").strip()
    try:
        client = SparqlClient(user_agent=f"{USER_AGENT} {contact}".rstrip(), timeout=args.timeout,
                              retries=args.retries, interval=args.interval)
        report, status = update_dataset(args.limit, args.page_size, client=client,
                                        merge_only=args.merge_only)
    except (OSError, csv.Error, ValueError) as exc:
        parser.exit(1, f"Could not update the Wikidata dataset: {exc}\n")
    print(f"{report['unique_ids']} unique Wikidata missions. Report: {QUALITY_PATH}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
