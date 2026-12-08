from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError
from unittest.mock import Mock

from pipeline.collectors import esa_collector as esa


NAV = b"""<table><tr><th>Sun</th><th>Solar System</th><th>Astrophysics</th>
<th>Fundamental Physics</th></tr><tr><td colspan="4">Implementation</td></tr>
<tr><td></td><td>Demo [2030]</td><td></td><td></td></tr></table>"""
HISTORY = b"""<table><tr><th>No.</th><th>Name</th><th>Purpose</th>
<th>Launch date</th><th>Note</th><th>Mission duration</th></tr>
<tr><td>1</td><td>Demo</td><td>Science</td><td>14.03.2031</td><td></td><td></td></tr>
<tr><td>1</td><td>Demo</td><td>Science</td><td>14.03.2031</td><td></td><td></td></tr>
<tr><td>-</td><td>Demo probe</td><td>Science</td><td>15.03.2031</td><td></td><td></td></tr>
</table>"""


class EsaCollectorTests(unittest.TestCase):
    def test_static_catalogs_and_malformed_page(self):
        self.assertEqual(esa.catalog_rows(NAV, "navigator")[0][1]["planned_launch_date"], "2030")
        self.assertEqual(esa.catalog_rows(HISTORY, "history")[0][1]["launch_date"], "2031-03-14")
        with self.assertRaisesRegex(ValueError, "table header"):
            esa.catalog_rows(b"<h1>Unavailable</h1>", "operations")

    def test_conflicting_values_are_retained(self):
        observations = [
            dict(official_source_url=esa.ORIGIN, source_type="history", retrieved_at="time",
                 fields={"launch_date": date})
            for date in ("2020", "2020-01-02", "2020-01-03")
        ]
        rows, conflicts = esa.summarize({"demo": {"name": "Demo"}}, {"demo": observations})
        self.assertEqual(rows["esa-demo"]["launch_date"], "")
        self.assertEqual(rows["esa-demo"]["source_observations"], observations)
        self.assertEqual(conflicts[0]["values"], ["2020-01-02", "2020-01-03"])

    def test_bounded_collection_csv_retries_provenance_and_preservation(self):
        bodies = {
            "/robots.txt": b"User-agent: *\nDisallow:\n",
            "/nav": NAV,
            "/history": HISTORY,
            "/detail": b"<p>A joint ESA and JAXA mission.</p>",
        }
        attempts = Counter()

        def opener(request, *, timeout):
            path = esa.urlsplit(request.full_url).path
            attempts[path] += 1
            if path == "/nav" and attempts[path] == 1:
                raise HTTPError(request.full_url, 429, "Retry", {}, None)
            return BytesIO(bodies[path])

        config = {
            "catalogs": {"navigator": "/nav", "history": "/history"},
            "missions": {"demo": {"name": "Demo"},
                         "demo-probe": {"name": "Demo probe", "history_event": True}},
            "details": [["/detail", {"demo": [
                ["participating_agencies", "joint ESA and JAXA", ["ESA", "JAXA"]],
                ["agency_role", "joint ESA and JAXA", "Joint mission"],
            ]}]],
        }
        clock = Mock(side_effect=range(0, 200, 5))
        client = esa.HttpClient(user_agent=esa.AGENT, opener=opener, sleep=Mock(), clock=clock)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "processed/esa.csv"
            seed = output.with_name("missions.csv")
            seed.parent.mkdir()
            seed.write_bytes(b"seed\n")
            original = sha256(seed.read_bytes()).digest()
            kwargs = dict(client=client, raw=root / "raw", output=output,
                          report_path=root / "evaluation/report.json")
            report = esa.collect(config, **kwargs)
            with output.open(encoding="utf-8", newline="") as stream:
                rows = {row["esa_record_id"]: row for row in csv.DictReader(stream)}
            self.assertEqual(report["unique_records"], 2)
            self.assertEqual(report["duplicate_observations"], 1)
            self.assertEqual(attempts["/nav"], 2)
            self.assertTrue(report["request_errors"])
            self.assertEqual(rows["esa-demo"]["launch_date"], "2031-03-14")
            self.assertEqual(rows["esa-demo"]["planned_launch_date"], "")
            self.assertEqual(rows["esa-demo-probe"]["launch_date"], "")
            self.assertEqual(rows["esa-demo-probe"]["launch_vehicle"], "")
            self.assertEqual(json.loads(rows["esa-demo"]["participating_agencies"]), ["ESA", "JAXA"])
            self.assertEqual(rows["esa-demo"]["agency_role"], "Joint mission")
            observations = json.loads(rows["esa-demo"]["source_observations"])
            self.assertEqual(observations[0]["official_source_url"], esa.ORIGIN + "nav")
            self.assertEqual(Path(observations[0]["raw_response"]).read_bytes(), NAV)
            self.assertEqual(observations[0]["fields"]["planned_launch_date"], "2030")
            old_report = Path(report["archive"]) / "collection_report.json"
            archived = old_report.read_bytes()
            self.assertNotEqual(esa.collect(config, **kwargs)["archive"], report["archive"])
            self.assertEqual(old_report.read_bytes(), archived)
            self.assertEqual(sha256(seed.read_bytes()).digest(), original)

    def test_limit(self):
        with self.assertRaisesRegex(ValueError, "one to thirty"):
            esa.collect({"missions": {f"mission-{i}": {} for i in range(31)}})
