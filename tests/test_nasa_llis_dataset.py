"""Offline LLIS expansion tests using synthetic public search hits."""

import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from pipeline.collectors._common import HttpClient
from pipeline.collectors.nasa_llis_collector import AGENT, FIELDS, ORIGIN
from pipeline.collectors.nasa_llis_dataset import classify, expand


SEARCHES = [
    {"term": "power", "domain": "Power", "cues": ["electrical power"]},
    {"term": "test", "domain": "Testing", "cues": ["verification"]},
]


def hit(lesson_id, *, title="Electrical power verification", **source):
    return {"_id": str(lesson_id), "_source": {
        "lesson_number": lesson_id, "restriction": "None", "title": title, **source
    }}


def page(*hits, total=None):
    return io.BytesIO(json.dumps({"hits": {"total": len(hits) if total is None else total,
                                          "hits": hits}}).encode())


class ExpansionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw = self.root / "raw"
        self.pilot = self.root / "pilot.csv"
        self.output = self.root / "output.csv"
        self.quality = self.root / "quality.json"

    def update(self, *responses, limit=3, merge_only=False):
        opener = Mock(side_effect=[io.BytesIO(b"User-agent: *\nDisallow:\n"), *responses])
        sleep = Mock()
        client = HttpClient(user_agent=AGENT, opener=opener, interval=2, sleep=sleep, clock=lambda: 1)
        report = expand(limit, 2, 2, SEARCHES, client=client, raw=self.raw, pilot=self.pilot,
                        pilot_report=self.root / "original.json", output=self.output,
                        quality=self.quality, merge_only=merge_only)
        return report, opener, sleep

    def rows(self):
        with self.output.open(encoding="utf-8", newline="") as stream:
            return {row["lesson_id"]: row for row in csv.DictReader(stream)}

    def test_multiterm_pagination_deduplication_and_classification(self):
        report, opener, sleep = self.update(
            page(hit(1), hit(2, title="Ambiguous"), total=3),
            page(hit(1)),
            page(hit(3, title="Public outreach")),
        )
        self.assertEqual(report["unique_lesson_ids"], ["1", "2", "3"])
        self.assertEqual(report["duplicate_hits"], 1)
        self.assertEqual(report["total_search_hits"], 4)
        self.assertEqual(report["relevance"], {"relevant": 1, "uncertain": 1, "irrelevant": 1})
        self.assertEqual(report["domain_distribution"], {"Power": 1, "Testing": 1})
        self.assertEqual(json.loads(self.rows()["1"]["matched_search_terms"]), ["power", "test"])
        self.assertEqual(len(json.loads(self.rows()["1"]["retrieval_history"])), 2)
        self.assertEqual(self.rows()["2"]["abstract"], "")
        requests = [json.loads(call.args[0].data) for call in opener.call_args_list[1:]]
        self.assertEqual([p["from"] for p in requests], [0, 0, 2])
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 2, 2])
        self.assertEqual(json.loads(self.quality.read_text(encoding="utf-8")), report)

    def test_resume_committed_hits_and_preserve_pilot_archive(self):
        with self.pilot.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerow({"lesson_id": "1", "subject": "Electrical power",
                             "original_lesson_url": ORIGIN + "/lesson/1", "retrieved_at": "2000"})
        pilot_archive = self.raw / "run-original"
        pilot_archive.mkdir(parents=True)
        seed = pilot_archive / "1.json"
        seed.write_bytes(b"preserved pilot bytes")
        original = self.pilot.read_bytes()

        first, _, _ = self.update(page(hit(2), hit(3)), KeyboardInterrupt(), limit=4)
        self.assertEqual(first["unique_lesson_count"], 2)
        self.assertEqual(first["runs"][0]["status"], "interrupted")
        second, opener, _ = self.update(page(hit(4)), limit=4)
        self.assertEqual(second["previously_archived_records"], 2)
        self.assertEqual(second["newly_collected_lessons"], 2)
        self.assertEqual(second["unique_lesson_count"], 4)
        self.assertEqual(second["search_pages_reused"], 1)
        self.assertEqual(opener.call_count, 2)
        self.assertEqual(self.pilot.read_bytes(), original)
        self.assertEqual(seed.read_bytes(), b"preserved pilot bytes")
        self.assertEqual(self.rows()["1"]["subject"], "Electrical power")

    def test_throttle_retry_then_stop_on_access_error(self):
        throttled = HTTPError(ORIGIN, 429, "fixture", {"Retry-After": "5"}, None)
        forbidden = HTTPError(ORIGIN, 403, "fixture", {}, None)
        report, opener, sleep = self.update(throttled, page(hit(1)), forbidden)
        self.assertEqual(report["unique_lesson_count"], 1)
        self.assertEqual(report["request_failures"], [{"error": "HTTP 403"}])
        self.assertEqual(opener.call_count, 4)
        self.assertIn(5, [call.args[0] for call in sleep.call_args_list])

    def test_classification_requires_evidence_and_keeps_multiple_domains(self):
        record = {"subject": "Verification of electrical power", "abstract": "",
                  "topics": [], "driving_event": "", "lesson_learned": "", "recommendations": ""}
        result = classify(record, SEARCHES)
        self.assertEqual(result["engineering_domains"], ["Power", "Testing"])
        self.assertIn("electrical power", result["classification_rationale"]["Power"])
        record["subject"] = "Overview"
        record["recommendations"] = "Revisit verification."
        self.assertEqual(classify(record, SEARCHES)["relevance"], "uncertain")

    def test_restricted_hits_are_excluded_from_dataset_and_archives(self):
        report, _, _ = self.update(
            page(hit(1, restriction="Restricted", lesson="Fixture restricted body"), hit(2)),
            page(hit(3)), limit=2,
        )
        self.assertEqual(report["unique_lesson_ids"], ["2", "3"])
        self.assertEqual(report["restricted_hits_withheld"], 1)
        for path in self.raw.glob("run-*/search-*.json"):
            self.assertNotIn(b"Fixture restricted body", path.read_bytes())
