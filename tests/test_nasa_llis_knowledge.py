import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.intelligence.lesson_extractor import extract_lesson, run


def lesson(**changes):
    return {
        "lesson_id": "123", "original_lesson_url": "https://llis.nasa.gov/lesson/123",
        "subject": "Synthetic lesson", "driving_event": "Nominal test with data collected.",
        "lesson_learned": "Keep the original wording.\nPreserve adjacent lines.",
        "recommendations": "Implement corrective actions across the test site.",
        "program_relation": "", "abstract": "",
        "engineering_domains": '["Thermal management", "Testing and verification"]',
        "classification_method": "literal_domain_cues_v1",
        "classification_rationale": '{"Thermal management":{"thermal design":"narrative"}}',
        **changes,
    }


class LessonKnowledgeTests(unittest.TestCase):
    def test_maps_official_fields_and_keeps_multiple_domains(self):
        row = lesson(program_relation="Original program label")
        record, _ = extract_lesson(row)
        self.assertEqual(record["lesson_learned"], row["lesson_learned"])
        self.assertEqual(record["applicable_program_or_mission"], row["program_relation"])
        self.assertEqual(len(record["engineering_domains"]), 2)
        self.assertEqual(record["problem_or_failure"], [])
        self.assertEqual(record["corrective_actions"], [])
        self.assertEqual(record["official_evidence"][0]["verification_status"], "source_attributed")

    def test_cause_candidate_exact_offsets_and_negation(self):
        row = lesson(driving_event="  The probable root cause of the event was a fixture fault. "
                     "The root cause of the second event was not identified during the investigation.")
        record, withheld = extract_lesson(row)
        candidate, = record["root_cause"]
        self.assertEqual(candidate["source_assertion"], "hedged_language")
        self.assertEqual(candidate["supporting_text"], row["driving_event"][
            candidate["start"]:candidate["end"]])
        self.assertEqual(candidate["verification_status"], "pending_review")
        self.assertEqual(withheld["root_cause"], 1)
        self.assertEqual(record["inferred_information"], [])
        self.assertIn("applicable_program_or_mission", record["missing_fields"])

    def test_duplicate_rows_and_review_workflow(self):
        row = lesson(driving_event="The root cause of the event was a fixture defect in the system.")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            output = root / "knowledge"
            review = root / "review.csv"
            report = root / "report.json"
            decisions = root / "decisions.csv"
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=row)
                writer.writeheader()
                writer.writerows([row, row])
            before = source.read_bytes()
            result = run(source, output, report, review)
            self.assertEqual(result["duplicate_knowledge_records"], 1)
            self.assertEqual(result["records_awaiting_human_verification"], 1)
            self.assertEqual(result["records_with_explicit_root_cause_wording"], 1)
            with review.open(encoding="utf-8", newline="") as stream:
                candidate, = csv.DictReader(stream)
            self.assertIn(candidate["supporting_text"], candidate["source_context"])
            for status in ("needs_more_evidence", "rejected", "verified"):
                decisions.write_text("evidence_id,verification_status,review_note\n"
                                     f"{candidate['evidence_id']},{status},Reviewer note\n",
                                     encoding="utf-8")
                result = run(source, output, report, review, decisions)
                item = json.loads(output.with_suffix(".jsonl").read_text(encoding="utf-8"))
                self.assertEqual(item["root_cause"][0]["verification_status"], status)
                self.assertEqual(result["records_awaiting_human_verification"],
                                 int(status == "needs_more_evidence"))
            self.assertEqual(source.read_bytes(), before)
            decisions.write_text("evidence_id,verification_status\nstale,verified\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "did not match"):
                run(source, output, report, review, decisions)
