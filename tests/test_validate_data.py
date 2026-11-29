import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.validate_data import main, validate_dataset


class ValidateDatasetTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.tables = {
            "missions": [
                ["mission_id", "name", "agency", "destination", "type", "outcome", "source_ids"],
                ["M1", "Test mission", "Test agency", "Moon", "Orbiter", "Failed", "S1; S2"],
            ],
            "failures": [
                ["failure_id", "mission_id", "mechanism", "subsystem", "source_id", "certainty"],
                ["F1", "M1", "Test mechanism", "Test subsystem", "S1", "documented mechanism"],
            ],
            "lessons": [
                ["lesson_id", "failure_id", "lesson", "verification_task", "source_id", "review_status"],
                ["L1", "F1", "Test lesson", "", "S1", "derived; review required"],
            ],
            "sources": [
                ["source_id", "publisher", "title", "url"],
                ["S1", "Test publisher", "Test report", "https://example.org/report"],
                ["S2", "Test publisher", "Test profile", "https://example.org/profile"],
            ],
            "relationships": [
                ["subject_id", "predicate", "object_id", "source_id", "review_status"],
                ["M1", "EXPERIENCED", "F1", "S1", "source supported"],
                ["F1", "SUGGESTS_LESSON", "L1", "S1", "derived"],
            ],
        }
        for table in self.tables:
            self.write_table(table)

    def write_table(self, table):
        with (self.directory / f"{table}.csv").open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(self.tables[table])

    def test_valid_records_and_optional_verification_task(self):
        report = validate_dataset(self.directory)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["total_records"], 7)
        self.assertEqual(report["files"]["lessons.csv"]["missing_values"]["verification_task"], 1)
        self.assertEqual(report["reference_integrity"]["relationship_endpoint"]["valid"], 4)

    def test_missing_mandatory_value_and_missing_evidence(self):
        self.tables["failures"][1][2] = " "
        self.tables["failures"][1][4] = ""
        self.write_table("failures")
        report = validate_dataset(self.directory)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([(issue["code"], issue["severity"]) for issue in report["issues"]],
                         [("missing_value", "error"), ("missing_evidence", "warning")])
        self.assertEqual(report["reference_integrity"]["source_reference"]["missing"], 1)

    def test_duplicate_primary_ids_and_records(self):
        row = self.tables["missions"][1]
        self.tables["missions"].extend([row.copy(), [row[0], "Other name", *row[2:]]])
        self.write_table("missions")
        report = validate_dataset(self.directory)
        summary = report["files"]["missions.csv"]
        self.assertEqual(summary["duplicate_records"], 1)
        self.assertEqual(summary["duplicate_primary_ids"], 2)
        self.assertIn("ambiguous_reference", {issue["code"] for issue in report["issues"]})

    def test_invalid_foreign_keys_and_source_references(self):
        self.tables["failures"][1][1] = "M404"
        self.tables["lessons"][1][4] = "S404"
        self.tables["missions"][1][-1] = "S1;;S2"
        for table in ("failures", "lessons", "missions"):
            self.write_table(table)
        report = validate_dataset(self.directory)
        self.assertEqual(report["reference_integrity"]["foreign_key"]["invalid"], 1)
        self.assertEqual(report["reference_integrity"]["source_reference"]["invalid"], 2)
        self.assertEqual(report["reference_integrity"]["source_reference"]["missing"], 0)

    def test_broken_and_wrong_type_relationship_endpoints(self):
        self.tables["relationships"][1][2] = "M1"
        self.tables["relationships"][2][0] = "F404"
        self.write_table("relationships")
        report = validate_dataset(self.directory)
        self.assertEqual(report["reference_integrity"]["relationship_endpoint"]["invalid"], 2)

    def test_relationship_endpoints_disagree_with_foreign_key(self):
        self.tables["missions"].append(["M2", *self.tables["missions"][1][1:]])
        self.tables["relationships"][1][0] = "M2"
        self.write_table("missions")
        self.write_table("relationships")
        report = validate_dataset(self.directory)
        self.assertEqual([issue["code"] for issue in report["issues"]],
                         ["relationship_foreign_key_mismatch"])

    def test_unavailable_files_headers_and_malformed_rows(self):
        (self.directory / "sources.csv").unlink()
        (self.directory / "failures.csv").write_bytes(b"\xff")
        self.tables["relationships"][0][0] = "wrong_header"
        self.tables["missions"].append(["short row"])
        self.write_table("relationships")
        self.write_table("missions")
        report = validate_dataset(self.directory)
        self.assertEqual({issue["code"] for issue in report["issues"]},
                         {"missing_file", "unreadable_csv", "invalid_header", "invalid_row_width"})
        self.assertGreater(report["reference_integrity"]["source_reference"]["unchecked"], 0)

    def test_invalid_category_and_url(self):
        self.tables["missions"][1][5] = "Unrecognized"
        self.tables["sources"][1][3] = "not a URL"
        self.write_table("missions")
        self.write_table("sources")
        report = validate_dataset(self.directory)
        self.assertEqual({issue["code"] for issue in report["issues"]},
                         {"invalid_category", "invalid_url"})

    def test_cli_writes_report_and_returns_severity_based_exit_code(self):
        output = self.directory / "report.json"
        arguments = ["--data-dir", str(self.directory), "--report", str(output)]
        self.tables["failures"][1][4] = ""
        self.write_table("failures")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(arguments), 0)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["status"],
                         "passed_with_warnings")

        self.tables["failures"][1][4] = "S404"
        self.write_table("failures")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(arguments), 1)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["status"], "failed")


if __name__ == "__main__":
    unittest.main()
