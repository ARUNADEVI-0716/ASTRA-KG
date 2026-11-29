"""Create a page-indexed NASA evidence pilot and conservative candidate extracts."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import re
from pathlib import Path

from ..collectors._common import ROOT, RequestError, atomic_output, dataset_lock, utc_timestamp, write_json
from .pdf_downloader import DownloadError, PdfDownloader, load_selection
from .pdf_extractor import HEADING, extract


CATALOG = ROOT / "data" / "processed" / "nasa_ntrs_reports.csv"
SELECTION = Path(__file__).with_name("nasa_pdf_selection.json")
PDFS = ROOT / "data" / "raw" / "nasa_ntrs" / "pdfs"
PAGES = ROOT / "data" / "processed" / "nasa_ntrs_pages.jsonl"
EVIDENCE = ROOT / "data" / "processed" / "nasa_ntrs_evidence.jsonl"
REPORT = ROOT / "data" / "evaluation" / "nasa_pdf_extraction_report.json"

RULES = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "mission_or_system_context": r"\bmission (?:objective|profile|was designed)|\bsystem consists of\b",
    "failure_event": r"\b(?:failed to|failure occurred|malfunctioned)\b",
    "affected_subsystem": r"\b(?:failed subsystem|affected component|subsystem failure)\b",
    "observed_symptom": (r"\b(?:was observed|unexpected readings?|"
                         r"loss of signal (?:was observed|occurred|was reported))\b"),
    "root_cause": r"\b(?:root cause|failure was caused by)\b",
    "contributing_factor": r"\b(?:contributing factors?|contributed to the failure)\b",
    "mission_consequence": r"\b(?:mission was (?:terminated|aborted)|resulted in loss of)\b",
    "corrective_action": r"\b(?:corrective actions?|was replaced|was redesigned)\b",
    "recommendation": r"\b(?:recommend(?:ed|s)? that|it is recommended|should be verified)\b",
    "lesson_learned": r"\b(?:lessons? learned|a lesson from)\b",
}.items()}


def candidates(page):
    """Find exact excerpts in extracted text and retain their character offsets."""
    if page["status"] != "text":
        return
    text = page["extracted_text"]
    boundaries = [(0, 0, None)]
    offset = 0
    for line in text.splitlines(keepends=True):
        if HEADING.fullmatch(line.strip()):
            boundaries.append((offset, offset + len(line), line.strip()))
        offset += len(line)
    boundaries.append((len(text), len(text), None))
    for (_, start, heading), (end, _, _) in zip(boundaries, boundaries[1:]):
        yield from section_candidates(page, text[start:end], start, heading)


def section_candidates(page, text, offset, heading):
    for match in re.finditer(r"[^.!?]+(?:[.!?]+|$)", text):
        excerpt = match.group().strip()
        if (not 35 <= len(excerpt) <= 600 or re.search(r"\.{5,}", excerpt)
                or re.match(r"(?:if|unless|assuming)\b", excerpt, re.IGNORECASE)):
            continue
        kinds = [kind for kind, rule in RULES.items() if rule.search(excerpt)]
        if not kinds:
            continue
        start = offset + match.start() + len(match.group()) - len(match.group().lstrip())
        end = start + len(excerpt)
        digest = sha256(f"{page['evidence_id']}:{start}:{end}".encode()).hexdigest()[:16]
        yield {**page, "evidence_id": f"ntrs-claim-{digest}", "page_evidence_id": page["evidence_id"],
               "evidence_type": "candidate_claim", "claim_status": "candidate_unverified",
               "candidate_types": kinds, "section_heading": heading,
               "extracted_text": excerpt, "text_start": start, "text_end": end}


def process(*, downloader=None, catalog=CATALOG, selection=SELECTION, pdfs=PDFS,
            pages_path=PAGES, evidence_path=EVIDENCE, report_path=REPORT):
    selected = list(load_selection(catalog, selection))
    downloader = downloader or PdfDownloader()
    page_records = []
    evidence = []
    documents = []
    attempts_before = downloader.attempt_count
    errors_before = len(downloader.request_errors)
    with dataset_lock(pdfs, name="NASA PDF processing"):
        for row in selected:
            citation_id = row["citation_id"]
            info = {"source_citation_id": citation_id, "catalog_title": row.get("title"),
                    "selection_rationale": row["rationale"]}
            documents.append(info)
            try:
                path, receipt = downloader.download(row, pdfs)
            except (DownloadError, RequestError, OSError, ValueError) as exc:
                info.update(download_status="failed", extraction_status="skipped", error=str(exc))
                continue
            info.update(receipt)
            result = extract(path)
            info.update(extraction_status=result.status, document_metadata=result.metadata,
                        page_status_counts=dict(Counter(page["status"] for page in result.pages)))
            if result.error:
                info["extraction_error"] = result.error
            for page in result.pages:
                record = {**page,
                          "evidence_id": f"ntrs-{citation_id}-{receipt['sha256'][:16]}-p{page['page_number']}",
                          "source_citation_id": citation_id, "source_sha256": receipt["sha256"],
                          "document_title": row.get("title") or result.metadata.get("title"),
                          "evidence_type": "source_page", "claim_status": "source_text",
                          "extraction_method": "pypdf_native",
                          "retrieval_timestamp": receipt["retrieval_timestamp"],
                          "source_document_url": receipt["source_document_url"],
                          "ntrs_record_url": receipt["ntrs_record_url"]}
                page_records.append(record)
                evidence.extend(candidates(record))

        for path, records in ((pages_path, page_records), (evidence_path, evidence)):
            path.parent.mkdir(parents=True, exist_ok=True)
            with atomic_output(path) as stream:
                for record in records:
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")

        counts = Counter(page["status"] for page in page_records)
        failed = sum(doc["extraction_status"] in {"failed", "skipped", "encrypted"}
                     for doc in documents)
        total = len(page_records)
        report = {
            "generated_at": utc_timestamp(), "documents_selected": len(selected),
            "documents_downloaded": sum(doc["download_status"] == "downloaded" for doc in documents),
            "documents_cached": sum(doc["download_status"] == "cached" for doc in documents),
            "documents_available": sum(doc["download_status"] in {"downloaded", "cached"}
                                       for doc in documents),
            "documents_failed": failed, "pages_processed": total,
            "pages_with_text": counts["text"], "pages_blank": counts["blank"],
            "pages_no_extractable_text": counts["no_extractable_text"], "pages_failed": counts["failed"],
            "text_page_percent": round(100 * counts["text"] / total, 2) if total else None,
            "candidate_evidence_count": len(evidence),
            "candidate_types": dict(Counter(kind for record in evidence for kind in record["candidate_types"])),
            "missing_source_references": sum(not all(record.get(field) for field in
                ("source_citation_id", "source_document_url", "source_sha256", "page_number"))
                for record in page_records + evidence),
            "request_attempts": downloader.attempt_count - attempts_before,
            "request_errors": downloader.request_errors[errors_before:],
            "documents": documents,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(report_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=SELECTION)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--retries", type=int, default=2)
    args = parser.parse_args(argv)
    if args.interval < 2:
        parser.error("--interval must be at least two seconds")
    try:
        downloader = PdfDownloader(timeout=args.timeout, interval=args.interval, retries=args.retries)
        report = process(downloader=downloader, selection=args.selection)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Could not process NASA PDFs: {exc}\n")
    print(f"{report['pages_processed']} pages and {report['candidate_evidence_count']} candidates. "
          f"Report: {REPORT}")
    return int(report["documents_failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
