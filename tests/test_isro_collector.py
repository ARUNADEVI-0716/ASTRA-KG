"""Offline tests for the public ISRO table and provenance mappings."""

import csv
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from pipeline.collectors._common import HttpClient
from pipeline.collectors.isro_collector import ORIGIN, assign_ids, collect, merge, parse_listing


def launch(*rows):
    header = "<tr><th>Sl No.</th><th>Name ⇅</th><th>Launch Date</th><th>Launcher Type</th><th>Payload</th><th>Remarks</th></tr>"
    return ("<table>" + header + "".join(rows) + "</table>").encode()


ROW = """<tr><td>1</td><td><a href="Fixture.html">Fixture &amp; test</a></td>
<td>Sep 02, 2023</td><td>PSLV</td><td><a href="A.html">A</a><br><a href="B.html">B</a></td>
<td>Mission Unsuccessful</td></tr>"""


class IsroTests(unittest.TestCase):
    def test_launch_based_payloads_and_failure(self):
        rows, errors = parse_listing(launch(ROW), "launch", ORIGIN + "LaunchMissions.html", "time")
        row, = rows
        self.assertEqual(errors, [])
        self.assertEqual(row["mission_name"], "Fixture & test")
        self.assertEqual(row["payloads"], ["A", "B"])
        self.assertEqual(row["mission_outcome"], "Mission Unsuccessful")
        self.assertEqual(row["operational_status"], "")
        self.assertEqual(row["source_date_text"], "Sep 02, 2023")
        self.assertEqual(row["detail_url"], ORIGIN + "Fixture.html")

    def test_spacecraft_category_status_and_missing_fields(self):
        body = b"""<table><tr><th>No</th><th>Satellite</th><th>Launch Date</th>
        <th>Launch Vehicle</th><th>Status</th></tr>
        <tr><td colspan="5">Space Science Missions</td></tr>
        <tr><td>2</td><td>Fixture craft</td><td></td><td></td><td>Not Operational</td></tr>
        <tr><td>3</td><td>Fixture craft 2</td><td></td><td></td><td>Launch unsuccessful</td></tr>
        </table>"""
        rows, errors = parse_listing(body, "spacecraft", ORIGIN, "time")
        self.assertEqual(errors, [])
        self.assertEqual(rows[0]["mission_category"], "Space Science Missions")
        self.assertEqual(rows[0]["launch_date"], "")
        self.assertEqual(rows[0]["operational_status"], "Not Operational")
        self.assertEqual(rows[0]["mission_outcome"], "")
        self.assertEqual(rows[1]["mission_outcome"], "Launch unsuccessful")
        self.assertEqual(rows[1]["operational_status"], "")

    def test_duplicate_rows_and_conflicting_observations(self):
        rows, _ = parse_listing(launch(ROW, ROW), "launch", ORIGIN, "time")
        assign_ids(rows)
        key = rows[0]["isro_record_id"]
        groups, duplicates, conflicts = merge(rows, [(key, {
            "official_source_url": ORIGIN + "Other.html", "launch_date": "2023-09-03"} )])
        self.assertEqual(duplicates, 1)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[key]["launch_date"], "2023-09-02")
        self.assertEqual(len(groups[key]["source_observations"]), 2)
        self.assertEqual(conflicts[0]["field"], "launch_date")

    def test_malformed_response(self):
        with self.assertRaisesRegex(ValueError, "table header"):
            parse_listing(b"<html>Unavailable</html>", "launch", ORIGIN, "time")

    def test_retry_archive_and_csv_output(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            error = HTTPError(ORIGIN, 503, "Fixture", {}, None)
            opener = Mock(side_effect=[error, BytesIO(launch(ROW))])
            client = HttpClient(user_agent="fixture", opener=opener, interval=0, sleep=Mock())
            report = collect({"listings": [{"kind": "launch", "path": "LaunchMissions.html",
                                            "selection": ["Fixture & test"]}]}, client=client,
                             raw=root / "raw", output=root / "output.csv", report_path=root / "report.json")
            self.assertEqual(report["unique_records"], 1)
            self.assertEqual(opener.call_count, 2)
            self.assertTrue(report["request_errors"][0]["retrying"])
            source = report["source_responses"][0]
            self.assertEqual(Path(source["raw_response"]).read_bytes(), launch(ROW))
            with (root / "output.csv").open(encoding="utf-8", newline="") as stream:
                row, = csv.DictReader(stream)
            self.assertEqual(row["official_source_url"], source["url"])
            self.assertEqual(row["retrieved_at"], source["retrieved_at"])
            self.assertEqual(json.loads(row["payloads"]), ["A", "B"])
