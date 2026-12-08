"""Test NTRS collection with synthetic citation records and no external network."""

import csv
from hashlib import sha256
from io import BytesIO
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

from pipeline.collectors.nasa_ntrs_collector import (
    ENDPOINT, ORIGIN, ROOT, NtrsClient, collect_reports, extract_citation,
)


def citation(citation_id, **fields):
    return {"id": citation_id, "title": f"Mock report {citation_id}",
            "distribution": "PUBLIC", **fields}


def response(rows, total=None):
    return BytesIO(json.dumps({
        "stats": {"total": len(rows) if total is None else total, "estimate": False},
        "results": rows, "aggregations": {},
    }).encode())


class NtrsTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.raw = directory / "raw"
        self.csv = directory / "reports.csv"
        self.report = directory / "report.json"

    def collect(self, opener, *, limit=2, page_size=1, terms=("mock engineering",)):
        sleeper = Mock()
        client = NtrsClient(interval=0, opener=opener, sleep=sleeper, clock=lambda: 10)
        result, status = collect_reports(
            limit, page_size, client=client, searches=[{"topic": "mock", "term": t} for t in terms],
            raw_dir=self.raw, csv_path=self.csv, report_path=self.report,
        )
        return result, status, sleeper

    def test_successful_metadata_pdf_links_and_rights(self):
        row = citation(123, abstract="Mock abstract", stiType="TECHNICAL_MEMORANDUM",
                       publications=[{"publicationDate": "2000-01-01"}],
                       center={"name": "Mock center"}, downloadsAvailable=True,
                       authorAffiliations=[{"meta": {"author": {"name": "Mock author"}}}],
                       subjectCategories=["Mock category"], copyright={"licenseType": "Mock value"},
                       sourceIdentifiers=[{"type": "Mock type", "number": "A"}], downloads=[
                           {"draft": False, "links": {"pdf": "/api/citations/123/downloads/mock.pdf"}},
                           {"draft": True, "links": {"pdf": "/api/citations/123/downloads/draft.pdf"}}])
        opener = Mock(return_value=response([row]))
        report, status, _ = self.collect(opener, limit=1)
        self.assertEqual(status, 0)
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data),
                         {"title": "mock engineering", "distribution": "PUBLIC", "highlight": False,
                          "page": {"size": 1, "from": 0}})
        with self.csv.open(encoding="utf-8", newline="") as stream:
            extracted, = csv.DictReader(stream)
        self.assertEqual(extracted["ntrs_id"], "123")
        self.assertEqual(extracted["ntrs_record_url"], f"{ORIGIN}/citations/123")
        self.assertEqual(json.loads(extracted["authors"]), ["Mock author"])
        self.assertEqual(json.loads(extracted["pdf_urls"]), [f"{ORIGIN}/api/citations/123/downloads/mock.pdf"])
        self.assertEqual(json.loads(extracted["copyright"]), row["copyright"])
        self.assertEqual(json.loads(extracted["publication_dates"]), ["2000-01-01"])
        self.assertEqual(report["field_completeness"]["pdf_urls"]["percent"], 100)
        self.assertTrue(list(self.raw.glob("run-*/*-response.json")))

    def test_pagination_deduplication_and_incremental_history(self):
        seed_dir = self.csv.parent / "seed"
        shutil.copytree(ROOT / "tests/fixtures/synthetic_seed", seed_dir)
        before_files = sorted(seed_dir.glob("*.csv"))
        self.assertEqual(len(before_files), 5)
        before_files = [path for path in before_files if path.name != "nasa_ntrs_reports.csv"]
        hashes = {path: sha256(path.read_bytes()).digest() for path in before_files}
        opener = Mock(side_effect=[response([citation(1)], 3), response([citation("1")], 3),
                                   response([citation(2)], 3)])
        report, status, _ = self.collect(opener)
        self.assertEqual(status, 0)
        self.assertEqual(report["duplicate_hits"], 1)
        offsets = [json.loads(call.args[0].data)["page"]["from"] for call in opener.call_args_list]
        self.assertEqual(offsets, [0, 1, 2])
        archived = {path: path.read_bytes() for path in self.raw.glob("run-*/*")}
        incremental = Mock(side_effect=[response([citation(2)], 2), response([citation(3)], 2)])
        report, status, _ = self.collect(incremental, limit=3)
        self.assertEqual(status, 0)
        self.assertEqual(report["unique_reports"], 3)
        self.assertEqual(report["duplicate_hits"], 2)
        self.assertEqual(report["output_duplicate_ids"], 0)
        self.assertEqual(len(report["runs"]), 2)
        self.assertEqual(archived, {path: path.read_bytes() for path in archived})
        self.assertEqual(hashes, {path: sha256(path.read_bytes()).digest() for path in before_files})

    def test_missing_optional_fields_and_bad_types_are_distinguished(self):
        record, errors = extract_citation(citation(1, abstract="No abstract available.",
                                                   publications=None, downloadsAvailable=False,
                                                   authorAffiliations="wrong type"), "timestamp", "mock")
        self.assertEqual(errors, ["authorAffiliations"])
        self.assertEqual(record["authors"], [])
        self.assertEqual(record["publication_dates"], [])
        self.assertEqual(record["mission_references"], [])
        self.assertIsNone(record["abstract"])
        report, status, _ = self.collect(
            Mock(return_value=response([citation(1, downloadsAvailable=False, keywords={})])), limit=1
        )
        self.assertEqual(status, 0)
        self.assertEqual(report["field_completeness"]["downloads_available"]["present"], 1)
        self.assertEqual(report["extraction_errors_by_field"], {"keywords": 1})
        self.assertEqual(report["field_completeness"]["authors"]["present"], 0)

    def test_malformed_response_is_archived_without_a_record(self):
        report, status, _ = self.collect(Mock(return_value=BytesIO(b"<html>mock error</html>")))
        self.assertEqual(status, 1)
        self.assertEqual(report["unique_reports"], 0)
        self.assertEqual(report["runs"][0]["status"], "failed")
        self.assertIn("Malformed NTRS response", report["failures"][0]["error"])
        raw, = self.raw.glob("run-*/*-response.json")
        self.assertEqual(raw.read_bytes(), b"<html>mock error</html>")

    def test_network_and_throttling_retry(self):
        error = HTTPError(ENDPOINT, 429, "Mock throttling", {"Retry-After": "6"}, None)
        opener = Mock(side_effect=[URLError("mock outage"), error, response([citation(1)])])
        report, status, sleep = self.collect(opener, limit=1)
        self.assertEqual(status, 0)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 6])
        self.assertEqual(report["runs"][0]["request_attempts"], 3)
        self.assertEqual(len(report["runs"][0]["request_errors"]), 2)

    def test_http_error_and_interruption_preserve_committed_data(self):
        for error, expected in ((KeyboardInterrupt(), 130),
                                (HTTPError(ENDPOINT, 403, "mock", {}, None), 1)):
            with self.subTest(error=type(error)):
                existing = len(list(self.raw.glob("run-*")))
                opener = Mock(side_effect=[response([citation(existing + 1)], 2), error])
                report, status, _ = self.collect(opener, limit=existing + 2)
                self.assertEqual(status, expected)
                self.assertEqual(report["unique_reports"], existing + 1)
                self.assertTrue(report["failures"])

    def test_nonpublic_and_invalid_records_are_excluded(self):
        private = citation(1)
        private["distribution"] = "OFFICE_ONLY"
        opener = Mock(return_value=response([private, {"id": True}, citation(2)]))
        report, status, _ = self.collect(opener, limit=3, page_size=3)
        self.assertEqual(status, 1)
        self.assertEqual(report["unique_reports"], 1)
        self.assertEqual(report["runs"][0]["excluded_nonpublic_hits"], 1)
        self.assertEqual(report["extraction_errors_by_field"], {"required_citation": 1})


if __name__ == "__main__":
    unittest.main()
