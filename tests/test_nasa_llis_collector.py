"""Offline tests with mocked LLIS shell and lesson response fixtures."""

import csv
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from pipeline.collectors._common import HttpClient
from pipeline.collectors.nasa_llis_collector import AGENT, ORIGIN, LessonError, collect, parse_lesson


ROBOTS = b"User-agent: *\nDisallow:\n"
SHELL = b"<html><script src='assets/llis.js'></script></html>"


def lesson(lesson_id="123", **extra):
    return json.dumps({"_id": lesson_id, "found": True, "_source": {
        "lesson_number": int(lesson_id), "title": "Fixture lesson", "restriction": "None", **extra
    }}).encode()


class LlisTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def collect(self, ids, *responses, retries=2):
        opener = Mock(side_effect=[BytesIO(ROBOTS), BytesIO(SHELL), *responses])
        sleep = Mock()
        client = HttpClient(user_agent=AGENT, interval=2, retries=retries, opener=opener,
                            sleep=sleep, clock=lambda: 1)
        report = collect([{"lesson_id": i, "rationale": "Synthetic fixture"} for i in ids],
                         client=client, raw_dir=self.directory / "archive",
                         output=self.directory / "lessons.csv", report_path=self.directory / "report.json")
        return report, opener, sleep

    def test_extracts_mixed_html_and_structured_fields(self):
        result = parse_lesson(lesson(
            recommendation="<ol><li>First &amp; second</li><li>Third.</li></ol>",
            lessonAbstract="None", organization={"name": "NASA fixture center"},
            categories={"name": ["Spacecraft", "None"]},
            documentName0="fixture.pdf", documentUrl0="/documents/test",
        ), "123", "timestamp")
        self.assertEqual(result["recommendations"], "First & second\nThird.")
        self.assertEqual(result["abstract"], "")
        self.assertEqual(result["topics"], ["Spacecraft"])
        self.assertEqual(result["attachments"][0]["url"], ORIGIN + "/documents/test")
        self.assertEqual(result["submitting_organization"], "NASA fixture center")
        self.assertEqual(result["original_lesson_url"], ORIGIN + "/lesson/123")
        self.assertEqual(result["mission_directorates"], [])

    def test_rejects_html_and_wrong_id(self):
        with self.assertRaises(LessonError):
            parse_lesson(SHELL, "123", "timestamp")
        with self.assertRaisesRegex(LessonError, "does not match"):
            parse_lesson(lesson("124"), "123", "timestamp")

    def test_deduplication_rate_limiting_csv_and_raw_output(self):
        payload = lesson(recommendation="<p>Preserved wording.</p>")
        report, opener, sleep = self.collect(["123", "123"], BytesIO(payload))
        self.assertEqual(report["unique_lesson_ids"], ["123"])
        self.assertEqual(report["duplicate_records"], 1)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 2])
        self.assertEqual(opener.call_count, 3)
        with (self.directory / "lessons.csv").open(encoding="utf-8", newline="") as stream:
            row, = csv.DictReader(stream)
        self.assertEqual(row["original_lesson_url"], ORIGIN + "/lesson/123")
        self.assertEqual(row["recommendations"], "Preserved wording.")
        self.assertEqual((Path(report["archive"]) / "123.json").read_bytes(), payload)
        self.assertEqual((Path(report["archive"]) / "lesson-shell.html").read_bytes(), SHELL)

    def test_http_retry_and_stop_on_block(self):
        throttle = HTTPError(ORIGIN, 429, "Too many requests", {"Retry-After": "6"}, None)
        blocked = HTTPError(ORIGIN, 403, "Forbidden", {}, None)
        report, opener, sleep = self.collect(
            ["123", "124", "125"], throttle, BytesIO(lesson()), blocked)
        self.assertEqual(report["records_extracted"], 1)
        self.assertEqual(report["failed_requests"], 1)
        self.assertEqual(opener.call_count, 5)
        self.assertIn(6, [call.args[0] for call in sleep.call_args_list])
        self.assertEqual(report["request_errors"][0]["retrying"], True)

    def test_unexpected_html_is_archived_and_stops(self):
        report, opener, _ = self.collect(["123", "124"], BytesIO(SHELL))
        self.assertEqual(report["parsing_failures"], 1)
        self.assertEqual(report["records_extracted"], 0)
        self.assertEqual(opener.call_count, 3)
        self.assertEqual((Path(report["archive"]) / "123.response").read_bytes(), SHELL)
