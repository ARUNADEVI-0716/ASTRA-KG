import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.intelligence.evidence_validator import validate
from pipeline.intelligence.lesson_review import (
    export_review, read_log, record_decision, review_rows, timestamp,
)


class LessonReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = self.root / "decisions.csv"
        self.url = "https://llis.nasa.gov/lesson/641"
        self.source = {"641": {"original_lesson_url": self.url, "subject": "Fixture lesson",
                               "lesson_learned": "A thermal issue. More context."}}
        self.candidate = {
            "evidence_id": "fixture", "lesson_id": "641", "parent_lesson_id": "641",
            "lesson_subject": "Fixture lesson", "source_url": self.url,
            "knowledge_field": "problem_or_failure", "candidate_type": "problem_or_failure",
            "source_field": "lesson_learned", "supporting_text": "A thermal issue.",
            "start": 0, "end": 16, "extraction_method": "literal_rule",
            "verification_status": "pending_review",
        }

    def test_exact_and_invalid_source_references(self):
        self.assertEqual(validate([self.candidate], self.source)[0]["validation_issues"], [])
        cases = [
            ({"start": -1}, "invalid_offsets"), ({"end": 999}, "invalid_offsets"),
            ({"start": True}, "invalid_offsets"), ({"end": 15}, "text_mismatch"),
            ({"supporting_text": "A Thermal issue."}, "text_mismatch"),
            ({"lesson_id": "999"}, "missing_lesson_id"),
            ({"source_url": self.url + "?extra"}, "invalid_source_url"),
            ({"source_field": "missing"}, "missing_source_field"),
            ({"extraction_method": "unknown"}, "invalid_extraction_method"),
            ({"verification_status": "unknown"}, "invalid_verification_status"),
        ]
        for change, issue in cases:
            with self.subTest(issue=issue):
                result, = validate([{**self.candidate, **change}], self.source)
                self.assertIn(issue, result["validation_issues"])
        dupes = validate([self.candidate, self.candidate.copy()], self.source)
        self.assertTrue(all("duplicate_candidate_id" in row["validation_issues"] for row in dupes))

    def test_human_decision_and_reopen_preserve_candidates(self):
        before = self.candidate.copy()
        results = validate([self.candidate], self.source)
        with self.assertRaisesRegex(ValueError, "explicit source check"):
            record_decision(results, "fixture", "verified", path=self.log)
        for status in ("needs_more_evidence", "rejected", "verified"):
            record_decision(results, "fixture", status, path=self.log,
                            source_checked=status == "verified", comments="Fixture review",
                            reason="Fixture reason", notes="Fixture follow-up")
            row, = review_rows(results, read_log(self.log))
            self.assertEqual(row["verification_status"], status)
            self.assertEqual(row["reviewer_comments"], "Fixture review")
            self.assertEqual(row["rejection_reason"], "Fixture reason")
            self.assertEqual(row["additional_evidence_notes"], "Fixture follow-up")
        record_decision(results, "fixture", "pending_review", path=self.log, reopen=True)
        row, = review_rows(results, read_log(self.log))
        self.assertEqual(row["verification_status"], "pending_review")
        self.assertEqual(len(read_log(self.log)), 4)
        self.assertEqual(self.candidate, before)

    def test_invalid_evidence_and_export(self):
        valid = validate([self.candidate], self.source)
        record_decision(valid, "fixture", "verified", path=self.log, source_checked=True,
                        reviewed_at="2020-01-01T09:30:00+05:30")
        invalid = validate([self.candidate], {"641": {**self.source["641"], "lesson_learned": "Changed"}})
        with self.assertRaisesRegex(ValueError, "valid evidence"):
            record_decision(invalid, "fixture", "verified", path=self.log, source_checked=True)
        with self.assertRaisesRegex(ValueError, "previous decision"):
            record_decision(valid, "fixture", "rejected", path=self.log, reviewed_at="2019-01-01T00:00:00Z")
        output = self.root / "export.csv"
        quality = self.root / "report.json"
        report = export_review(invalid, read_log(self.log), output, quality)
        self.assertEqual(report["automated_validation"]["invalid_evidence_references"], 1)
        self.assertEqual(report["human_review"]["verified"], 0)
        with output.open(encoding="utf-8", newline="") as stream:
            result, = csv.DictReader(stream)
        self.assertEqual(result["reviewer_decision"], "verified")
        self.assertEqual(result["verification_status"], "pending_review")
        self.assertEqual(result["review_timestamp"], "2020-01-01T04:00:00.000000+00:00")
        with self.assertRaisesRegex(ValueError, "offset"):
            timestamp("2020-01-01T00:00:00")
