"""Incremental dataset tests with synthetic archives and mocked endpoint responses."""

import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from pipeline.collectors.wikidata_collector import (
    CSV_FIELDS, ENDPOINT, SparqlClient, dataset_lock, write_csv,
)
from pipeline.collectors.wikidata_dataset import LEGACY_FIELDS, update_dataset
from test_wikidata_collector import discovery_row, metadata_row, mocked_response


Q1, Q2, Q3 = ("Q900000001", "Q900000002", "Q900000003")


class WikidataDatasetTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.raw = Path(temporary.name) / "raw"
        self.dataset = Path(temporary.name) / "data" / "wikidata_missions.csv"
        self.report = Path(temporary.name) / "evaluation" / "report.json"

    def archive(self, name, qid, destinations, *, legacy=False):
        folder = self.raw / name
        folder.mkdir(parents=True)
        snapshot = folder / "missions.csv"
        row = dict.fromkeys(CSV_FIELDS, "")
        row.update(wikidata_id=qid, wikidata_source_url=f"https://www.wikidata.org/wiki/{qid}",
                   retrieved_at=f"2000-01-0{1 if legacy else 2}T00:00:00+00:00",
                   destination=[{"value": value} for value in destinations])
        if legacy:
            row["end_date"] = [{"value": "1999-01-01T00:00:00Z"}]
            row["mission_status"] = [{"value": "Mock deprecated mapping"}]
        write_csv(snapshot, {qid: row})
        if legacy:
            with snapshot.open(encoding="utf-8", newline="") as stream:
                rows = list(csv.DictReader(stream))
            with snapshot.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=[f for f in CSV_FIELDS if f in LEGACY_FIELDS],
                                        extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
        (folder / "001-metadata.json").write_bytes(b"mock historical raw response")
        return snapshot

    def update(self, *, limit=100, opener=None, merge_only=False, pilot_reports=()):
        client = SparqlClient(opener=opener or Mock(side_effect=AssertionError("Unexpected request")),
                              interval=0, retries=0)
        return update_dataset(limit, 1, client=client, merge_only=merge_only, raw_dir=self.raw,
                              dataset_path=self.dataset, quality_path=self.report,
                              pilot_reports=pilot_reports)

    def rows(self):
        with self.dataset.open(encoding="utf-8", newline="") as stream:
            return {row["wikidata_id"]: row for row in csv.DictReader(stream)}

    def test_merge_keeps_history_and_multivalued_metadata_and_preserves_archives(self):
        first = self.archive("run-first", Q1, ["Moon", "Mars"], legacy=True)
        self.archive("run-second", Q1, ["Mars", "Vesta"])
        pilot = self.raw.parent / "pilot.json"
        pilot.write_text(json.dumps({"extracted_csv": str(first), "status": "completed",
                                     "request_attempts": 2}), encoding="utf-8")
        originals = {path: path.read_bytes() for path in [pilot, *self.raw.glob("run-*/*")]}
        report, status = self.update(merge_only=True, pilot_reports=(pilot,))
        self.assertEqual(status, 0)
        self.assertEqual(report["collection_runs"], 2)
        self.assertEqual(report["input_observations"], 2)
        self.assertEqual(report["duplicate_id_occurrences"], 1)
        self.assertEqual(report["unique_ids"], 1)
        self.assertEqual(report["output_duplicate_ids"], 0)
        self.assertEqual(report["excluded_legacy_or_unsupported_values"], 2)
        self.assertEqual(report["field_completeness"]["destination"]["percent"], 100)
        self.assertEqual(report["field_completeness"]["end_date"]["missing"], 1)
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), report)
        self.assertEqual(report["dataset_sha256"], sha256(self.dataset.read_bytes()).hexdigest())
        row = self.rows()[Q1]
        self.assertEqual([entry["value"] for entry in json.loads(row["destination"])],
                         ["Mars", "Moon", "Vesta"])
        self.assertEqual(row["end_date"], "")
        self.assertEqual(row["mission_status"], "")
        self.assertEqual([entry["run_id"] for entry in json.loads(row["retrieval_history"])],
                         ["run-first", "run-second"])
        first_csv = self.dataset.read_bytes()
        self.update(merge_only=True, pilot_reports=(pilot,))
        self.assertEqual(self.dataset.read_bytes(), first_csv)
        self.assertEqual({path: path.read_bytes() for path in originals}, originals)

    def test_incremental_run_skips_existing_ids_and_stops_at_total_target(self):
        self.archive("run-first", Q1, ["Moon"])
        opener = Mock(side_effect=[
            BytesIO(mocked_response([discovery_row(Q1)])),
            BytesIO(mocked_response([discovery_row(Q2)])),
            BytesIO(mocked_response([metadata_row(Q2, "mission_name", "Mock mission")], metadata=True)),
        ])
        report, status = self.update(limit=2, opener=opener)
        self.assertEqual(status, 0)
        self.assertEqual(set(self.rows()), {Q1, Q2})
        metadata_request = parse_qs(urlsplit(opener.call_args.args[0].full_url).query)["query"][0]
        self.assertIn(f"VALUES ?mission {{ wd:{Q2} }}", metadata_request)
        self.assertNotIn(Q1, metadata_request)
        last_run = next(run for run in report["runs"] if run["status"] == "completed")
        self.assertEqual(last_run["previously_collected_occurrences_skipped"], 1)
        self.assertTrue(Path(last_run["report_path"]).is_file())
        self.update(limit=2)

    def test_interrupted_collection_recovers_committed_batch_then_resumes(self):
        interrupted = Mock(side_effect=[
            BytesIO(mocked_response([discovery_row(Q1)])),
            BytesIO(mocked_response([metadata_row(Q1, "mission_name", "Mock first")], metadata=True)),
            KeyboardInterrupt,
        ])
        report, status = self.update(limit=2, opener=interrupted)
        self.assertEqual(status, 130)
        self.assertEqual(report["runs_by_status"], {"interrupted": 1})
        self.assertEqual(set(self.rows()), {Q1})
        original_run = next(self.raw.glob("run-*"))
        originals = {path: path.read_bytes() for path in original_run.iterdir()}
        self.assertTrue(any(path.name.startswith("batch-") for path in originals))
        resumed = Mock(side_effect=[
            BytesIO(mocked_response([discovery_row(Q1)])),
            BytesIO(mocked_response([discovery_row(Q2)])),
            BytesIO(mocked_response([metadata_row(Q2, "mission_name", "Mock second")], metadata=True)),
        ])
        report, status = self.update(limit=2, opener=resumed)
        self.assertEqual(status, 0)
        self.assertEqual(set(self.rows()), {Q1, Q2})
        self.assertEqual(report["runs_by_status"], {"interrupted": 1, "completed": 1})
        self.assertEqual(report["duplicate_id_occurrences"], 0)
        self.assertEqual({path: path.read_bytes() for path in original_run.iterdir()}, originals)

    def test_failed_collection_preserves_committed_rows_and_reports_failure(self):
        failed = Mock(side_effect=[
            BytesIO(mocked_response([discovery_row(Q1)])),
            BytesIO(mocked_response([metadata_row(Q1, "mission_name", "Mock first")], metadata=True)),
            HTTPError(ENDPOINT, 503, "Unavailable", {}, None),
        ])
        report, status = self.update(limit=2, opener=failed)
        self.assertEqual(status, 1)
        self.assertEqual(report["unique_ids"], 1)
        self.assertEqual(report["runs_by_status"], {"partial": 1})
        self.assertEqual(report["failures"][0]["error"], "HTTP 503")
        self.assertEqual(report["failures"][0]["stage"], "discovery-mars")
        self.assertEqual(report["runs"][0]["request_errors"][0]["error"], "HTTP 503")
        self.assertEqual(set(self.rows()), {Q1})

    def test_lock_rejects_concurrent_update_and_releases_after_exit(self):
        with dataset_lock(self.raw):
            with self.assertRaisesRegex(OSError, "Another Wikidata dataset command"):
                self.update()
        report, status = self.update(merge_only=True)
        self.assertEqual(status, 0)
        self.assertEqual(report["unique_ids"], 0)


if __name__ == "__main__":
    unittest.main()
