"""Collect public NASA Technical Reports Server citation metadata."""

import argparse
from collections import Counter, deque
import csv
import json
import os
from pathlib import Path
from tempfile import mkdtemp
from urllib.parse import urljoin, urlsplit
from urllib.request import Request

from ._common import (
    ROOT, HttpClient, RequestError, artifact_path, atomic_output, dataset_lock,
    field_completeness, utc_timestamp, write_json,
)


ORIGIN = "https://ntrs.nasa.gov"
ENDPOINT = f"{ORIGIN}/api/citations/search"
USER_AGENT = "ASTRA-KG/0.1 (NASA NTRS research metadata collector)"
QUERIES = Path(__file__).with_name("nasa_ntrs_queries.json")
RAW_DIR = ROOT / "data" / "raw" / "nasa_ntrs"
CSV_PATH = ROOT / "data" / "processed" / "nasa_ntrs_reports.csv"
REPORT_PATH = ROOT / "data" / "evaluation" / "nasa_ntrs_collection_report.json"
MAX_QUERY_RESULTS = 10_000

FIELDS = (
    "ntrs_id", "title", "abstract", "authors", "publication_dates", "center",
    "document_type", "document_type_details", "subject_categories", "keywords",
    "mission_references", "distribution", "distribution_date", "dissemination",
    "downloads_available", "only_abstract", "pdf_urls", "copyright", "license_type",
    "report_numbers", "source_identifiers", "legacy_accession_number",
    "ntrs_record_url", "retrieved_at", "search_terms", "retrieval_history",
)


class NtrsError(Exception):
    """A search response or mandatory citation field is invalid."""


class NtrsClient(HttpClient):
    """Client for the public NTRS citation search API."""

    def __init__(self, *, user_agent=USER_AGENT, **kwargs):
        super().__init__(user_agent=user_agent, **kwargs)

    def search(self, term, offset, size, archive, *, stage):
        params = {"title": term, "distribution": "PUBLIC", "highlight": False,
                  "page": {"size": size, "from": offset}}
        request = Request(ENDPOINT, data=json.dumps(params).encode("utf-8"),
                          headers={"Content-Type": "application/json", "Accept": "application/json"})
        body = self.request(request, stage=stage)
        archive(body)
        try:
            payload = json.loads(body)
            results = payload["results"]
            stats = payload["stats"]
            total = stats["total"]
            estimate = stats["estimate"]
            if (not isinstance(results, list) or len(results) > size or type(total) is not int
                    or total < 0 or type(estimate) is not bool):
                raise ValueError("Invalid results or pagination statistics")
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise NtrsError(f"Malformed NTRS response: {exc}") from exc
        return results, total, estimate


def extract_citation(row, retrieved_at, term):
    """Return a citation and any malformed optional field paths."""
    citation_id = row.get("id") if isinstance(row, dict) else None
    if isinstance(citation_id, str) and citation_id.isascii() and citation_id.isdecimal():
        try:
            citation_id = int(citation_id)
        except ValueError as exc:
            raise NtrsError("Citation id is too large to parse") from exc
    if type(citation_id) is not int or citation_id < 1:
        raise NtrsError("Citation lacks a valid positive integer id")
    if not isinstance(row.get("title"), str) or not row["title"].strip():
        raise NtrsError("Citation lacks a valid title")
    if not isinstance(row.get("distribution"), str) or not row["distribution"]:
        raise NtrsError("Citation lacks a valid distribution value")
    if row["distribution"] != "PUBLIC":
        return None, []

    errors = []

    def read(mapping, key, kind, path=None):
        value = mapping.get(key)
        if value is not None and type(value) is not kind:
            errors.append(path or key)
            return None
        return value

    def objects(key):
        for index, value in enumerate(read(row, key, list) or []):
            path = f"{key}[{index}]"
            if isinstance(value, dict):
                yield path, value
            else:
                errors.append(path)

    def strings(key):
        values = read(row, key, list) or []
        for index, value in enumerate(values):
            if not isinstance(value, str):
                errors.append(f"{key}[{index}]")
        return [value for value in values if isinstance(value, str) and value.strip()]

    authors = []
    for path, item in objects("authorAffiliations"):
        meta = read(item, "meta", dict, f"{path}.meta") or {}
        author = read(meta, "author", dict, f"{path}.meta.author") or {}
        name = read(author, "name", str, f"{path}.meta.author.name")
        if name:
            authors.append(name)

    dates = []
    for path, item in objects("publications"):
        date = read(item, "publicationDate", str, f"{path}.publicationDate")
        if date:
            dates.append(date)

    pdf_urls = []
    for path, item in objects("downloads"):
        if read(item, "draft", bool, f"{path}.draft") is True:
            continue
        links = read(item, "links", dict, f"{path}.links") or {}
        pdf = read(links, "pdf", str, f"{path}.links.pdf")
        if not pdf and item.get("mimetype") == "application/pdf":
            pdf = read(links, "original", str, f"{path}.links.original")
        if pdf:
            try:
                url = urljoin(ORIGIN, pdf)
                parts = urlsplit(url)
                if (parts.scheme, parts.netloc) == ("https", "ntrs.nasa.gov") and parts.path.startswith(
                    f"/api/citations/{citation_id}/downloads/"
                ):
                    pdf_urls.append(url)
                else:
                    errors.append(f"{path}.links")
            except ValueError:
                errors.append(f"{path}.links")

    rights = read(row, "copyright", dict) or {}
    legacy = read(row, "legacyMeta", dict) or {}
    record = {
        "ntrs_id": citation_id,
        "title": row["title"],
        "abstract": available_abstract(read(row, "abstract", str)),
        "authors": list(dict.fromkeys(authors)),
        "publication_dates": list(dict.fromkeys(dates)),
        "center": read(row, "center", dict),
        "document_type": read(row, "stiType", str),
        "document_type_details": read(row, "stiTypeDetails", str),
        "subject_categories": strings("subjectCategories"),
        "keywords": strings("keywords"),
        "mission_references": [],
        "distribution": row["distribution"],
        "distribution_date": read(row, "distributionDate", str),
        "dissemination": read(row, "disseminated", str),
        "downloads_available": read(row, "downloadsAvailable", bool),
        "only_abstract": read(row, "onlyAbstract", bool),
        "pdf_urls": list(dict.fromkeys(pdf_urls)),
        "copyright": rights,
        "license_type": read(rights, "licenseType", str, "copyright.licenseType"),
        "report_numbers": strings("otherReportNumbers"),
        "source_identifiers": [item for _, item in objects("sourceIdentifiers")],
        "legacy_accession_number": read(legacy, "accessionNumber", str, "legacyMeta.accessionNumber"),
        "ntrs_record_url": f"{ORIGIN}/citations/{citation_id}",
        "retrieved_at": retrieved_at,
        "search_terms": [term],
        "retrieval_history": [],
    }
    return record, errors


def available_abstract(value):
    if value and value.strip().rstrip(".").casefold() not in {"", "no abstract available"}:
        return value
    return None


def write_csv(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with atomic_output(path) as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for record in records.values():
            writer.writerow({
                field: (json.dumps(value, ensure_ascii=False) if value else "")
                if isinstance(value, (list, dict)) else value
                for field, value in record.items()
            })


def rebuild(raw_dir, csv_path, report_path):
    """Rebuild derived outputs from committed page snapshots, including partial runs."""
    records = {}
    summaries = []
    failures = []
    extraction_counts = Counter()
    for run_dir in sorted(raw_dir.glob("run-*")):
        start_path = run_dir / "collection_start.json"
        if not start_path.is_file():
            continue
        start = json.loads(start_path.read_text(encoding="utf-8"))
        final_path = run_dir / "collection_report.json"
        final = (json.loads(final_path.read_text(encoding="utf-8")) if final_path.is_file()
                 else {"status": "interrupted", "failures": [{"error": "Run ended before finalization"}]})
        pages = sorted(run_dir.glob("batch-*.json"))
        run_ids = set()
        hits = skipped_public = duplicates = 0
        for path in pages:
            page = json.loads(path.read_text(encoding="utf-8"))
            hits += page["hits"]
            skipped_public += page["excluded_nonpublic"]
            duplicates += page["duplicate_hits"]
            for error in page["extraction_errors"]:
                extraction_counts.update(error["fields"])
            for item in page["records"]:
                item["abstract"] = available_abstract(item["abstract"])
                citation_id = item["ntrs_id"]
                run_ids.add(citation_id)
                history = {"run_id": run_dir.name, "retrieved_at": item["retrieved_at"],
                           "search_term": page["term"], "raw_response": page["raw_response"]}
                previous = records.get(citation_id)
                if previous:
                    latest = item if item["retrieved_at"] >= previous["retrieved_at"] else previous
                    item = {**latest, "search_terms": sorted(set(
                        previous["search_terms"] + item["search_terms"])),
                        "retrieval_history": previous["retrieval_history"]}
                item["retrieval_history"].append(history)
                records[citation_id] = item
        failures.extend({"run_id": run_dir.name, **failure} for failure in final["failures"])
        summaries.append({
            **start, "run_id": run_dir.name, "status": final["status"], "pages": len(pages),
            "hits": hits, "unique_citations": len(run_ids), "duplicate_hits": duplicates,
            "excluded_nonpublic_hits": skipped_public,
            "new_unique_reports": final.get("new_unique_reports"),
            "request_attempts": final.get("request_attempts"),
            "request_errors": final.get("request_errors", []),
            "report_path": artifact_path(final_path) if final_path.is_file() else None,
        })

    for record in records.values():
        record["retrieval_history"].sort(key=lambda item: item["retrieved_at"])
    completeness_records = {
        citation_id: {field: is_present(value) for field, value in row.items()}
        for citation_id, row in records.items()
    }
    report = {
        "generated_at": utc_timestamp(),
        "source_endpoint": ENDPOINT,
        "dataset": artifact_path(csv_path),
        "unique_reports": len(records),
        "duplicate_hits": sum(run["duplicate_hits"] for run in summaries),
        "output_duplicate_ids": 0,
        "runs": summaries,
        "failures": failures,
        "extraction_errors_by_field": dict(sorted(extraction_counts.items())),
        "field_completeness": field_completeness(completeness_records, FIELDS),
        "unsupported_fields": {"mission_references": "The citation schema has no dedicated mission field."},
    }
    write_csv(csv_path, dict(sorted(records.items())))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    write_json(report_path, report)
    return records, report


def is_present(value):
    return type(value) is bool or bool(value)


def collect_reports(limit=20, page_size=2, *, searches=None, pages_per_query=10, client=None,
                    raw_dir=RAW_DIR, csv_path=CSV_PATH, report_path=REPORT_PATH):
    """Collect new IDs towards a total target and leave an immutable run archive."""
    if not 1 <= limit <= 100 or not 1 <= page_size <= 100 or not 1 <= pages_per_query <= 100:
        raise ValueError("limit, page size and pages per query must be 1–100")
    if searches is None:
        searches = json.loads(QUERIES.read_text(encoding="utf-8"))
    if not searches or any(not item["term"].strip() for item in searches):
        raise ValueError("Provide at least one non-blank search term")
    client = client if client is not None else NtrsClient()
    with dataset_lock(raw_dir, name="NASA NTRS collection"):
        paths = raw_dir, csv_path, report_path
        records, report = rebuild(*paths)
        known = set(records)
        if len(known) >= limit:
            return report, 0
        run_dir = Path(mkdtemp(prefix="run-", dir=raw_dir))
        start = {"started_at": utc_timestamp(), "target": limit, "page_size": page_size,
                 "pages_per_query": pages_per_query, "searches": searches}
        write_json(run_dir / "collection_start.json", start)
        pending = deque((search, 0, 0) for search in searches)
        attempts_before = client.attempt_count
        errors_before = len(client.request_errors)
        page_number = 0
        failures = []
        interrupted = False
        seen = set()
        try:
            while pending and len(known | seen) < limit:
                search, offset, pages = pending.popleft()
                term = search["term"]
                size = min(page_size, limit - len(known | seen), MAX_QUERY_RESULTS - offset)
                page_number += 1
                raw_path = run_dir / f"{page_number:03d}-response.json"

                def archive(body):
                    with atomic_output(raw_path, binary=True) as stream:
                        stream.write(body)

                try:
                    rows, total, estimate = client.search(term, offset, size, archive, stage=term)
                except (NtrsError, RequestError) as exc:
                    failures.append({"term": term, "offset": offset, "error": str(exc)})
                    break
                page = {"term": term, "offset": offset, "hits": len(rows), "duplicate_hits": 0,
                        "excluded_nonpublic": 0, "raw_response": artifact_path(raw_path),
                        "records": [], "extraction_errors": []}
                retrieved_at = utc_timestamp()
                page_ids = set()
                for index, row in enumerate(rows):
                    try:
                        record, errors = extract_citation(row, retrieved_at, term)
                    except NtrsError as exc:
                        page["extraction_errors"].append({"row": index, "fields": ["required_citation"],
                                                          "error": str(exc)})
                        continue
                    if record is None:
                        page["excluded_nonpublic"] += 1
                        continue
                    if errors:
                        page["extraction_errors"].append({"row": index, "fields": errors,
                                                          "ntrs_id": record["ntrs_id"]})
                    citation_id = record["ntrs_id"]
                    if citation_id in known or citation_id in seen or citation_id in page_ids:
                        page["duplicate_hits"] += 1
                    page_ids.add(citation_id)
                    page["records"].append(record)
                write_json(run_dir / f"batch-{page_number:03d}.json", page)
                seen.update(page_ids)
                offset += len(rows)
                if (len(rows) == size and (estimate or offset < total)
                        and offset < MAX_QUERY_RESULTS and pages + 1 < pages_per_query):
                    pending.append((search, offset, pages + 1))
        except KeyboardInterrupt:
            failures.append({"error": "Interrupted during collection"})
            interrupted = True

        count = len(seen - known)
        status = ("interrupted" if interrupted else "partial" if failures and count else
                  "failed" if failures else "completed" if len(known) + count >= limit else "exhausted")
        final = {"status": status, "finished_at": utc_timestamp(), "new_unique_reports": count,
                 "request_attempts": client.attempt_count - attempts_before,
                 "request_errors": client.request_errors[errors_before:], "failures": failures}
        write_json(run_dir / "collection_report.json", final)
        _, report = rebuild(*paths)
        return report, 130 if interrupted else int(status != "completed")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, help="total unique citation target (1–100)")
    parser.add_argument("--page-size", type=int, default=2, help="maximum results per search request")
    parser.add_argument("--pages-per-query", type=int, default=10)
    parser.add_argument("--term", action="append", help="replace default title searches (repeatable)")
    parser.add_argument("--timeout", type=float, default=25)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--interval", type=float, default=2)
    args = parser.parse_args(argv)
    if args.interval < 2:
        parser.error("--interval must be at least two seconds")
    contact = os.environ.get("NTRS_CONTACT", "").strip()
    try:
        client = NtrsClient(user_agent=f"{USER_AGENT} {contact}".rstrip(), timeout=args.timeout,
                            retries=args.retries, interval=args.interval)
        searches = ([{"topic": "custom", "term": term} for term in args.term] if args.term else None)
        report, status = collect_reports(args.limit, args.page_size, searches=searches,
                                         pages_per_query=args.pages_per_query, client=client)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not update the NASA NTRS dataset: {exc}\n")
    print(f"{report['unique_reports']} unique public NTRS citations. Report: {REPORT_PATH}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
