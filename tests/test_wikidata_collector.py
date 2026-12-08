"""Offline collector tests. All SPARQL responses and query entities are mocked."""

import csv
from hashlib import sha256
from io import BytesIO
import json
import shutil
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from pipeline.collectors.wikidata_collector import (
    CollectionError, CSV_FIELDS, ENDPOINT, METADATA_FIELDS, QUERIES, ROOT, SparqlClient,
    collect_missions, extract_metadata, parse_bindings, retry_after_seconds,
)


# Synthetic response fixtures. These IDs and labels are never exported to project data.
ENTITY = "http://www.wikidata.org/entity/"


def term(value, kind="literal"):
    return {"type": kind, "value": value}


def discovery_row(qid):
    return {"mission": term(ENTITY + qid, "uri")}


def metadata_row(qid, field, value, kind="literal", label=None):
    row = {**discovery_row(qid), "field": term(field), "value": term(value, kind)}
    if label:
        row["label"] = term(label)
    return row


def mocked_response(rows, *, metadata=False):
    variables = ["mission", "field", "value", "label"] if metadata else ["mission"]
    return json.dumps({"head": {"vars": variables}, "results": {"bindings": rows}}).encode()


class WikidataCollectorTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def collect_mocked(self, opener, *, limit=3, page_size=1):
        client = SparqlClient(opener=opener, interval=0, sleep=Mock())
        return collect_missions(limit, page_size, client=client, raw_dir=self.directory / "raw",
                                mode="mocked")

    def test_successful_response_and_missing_optional_fields(self):
        rows = [metadata_row("Q900000001", "mission_name", "Mock mission")]
        parsed = parse_bindings(mocked_response(rows, metadata=True))
        self.assertEqual(parsed, rows)
        records, duplicates = extract_metadata(parsed, {"Q900000001"}, "2000-01-01T00:00:00+00:00")
        record = records["Q900000001"]
        self.assertEqual(record["wikidata_source_url"], "https://www.wikidata.org/wiki/Q900000001")
        self.assertEqual(record["mission_name"], [{"value": "Mock mission"}])
        for field in set(METADATA_FIELDS) - {"mission_name"}:
            self.assertEqual(record[field], [])
        self.assertEqual(duplicates, 0)

    def test_multiple_values_and_repeated_metadata_bindings(self):
        first = metadata_row("Q900000002", "operating_agency", ENTITY + "Q900000021",
                             "uri", "Mock agency A")
        second = metadata_row("Q900000002", "operating_agency", ENTITY + "Q900000022",
                              "uri", "Mock agency B")
        unlabelled = metadata_row("Q900000002", "operating_agency", ENTITY + "Q900000021", "uri")
        unknown = metadata_row("Q900000002", "state_of_use", "anonymous", "bnode")
        records, duplicates = extract_metadata([second, unlabelled, first, unknown],
                                               {"Q900000002"}, "2000-01-01T00:00:00+00:00")
        agency = records["Q900000002"]["operating_agency"]
        self.assertEqual([entry["label"] for entry in agency], ["Mock agency A", "Mock agency B"])
        self.assertEqual(len({entry["value"] for entry in agency}), 2)
        self.assertEqual(records["Q900000002"]["mission_status"], [])
        self.assertEqual(duplicates, 1)

    def test_audited_query_property_mappings(self):
        query = (QUERIES / "mission_metadata.sparql").read_text(encoding="utf-8")
        direct = {
            "P137": "operating_agency", "P619": "launch_date", "P31": "mission_type",
            "P1444": "destination", "P397": "parent_astronomical_body", "P1876": "spacecraft",
            "P375": "launch_vehicle", "P17": "country", "P5817": "state_of_use",
            "P856": "official_website",
        }
        self.assertEqual(dict(re.findall(r'\(wdt:(P\d+) "(\w+)"\)', query)), direct)
        self.assertIn('(wd:Q797476 pq:P585 "launch_date")', query)
        self.assertIn('(wd:Q797476 pq:P1444 "destination")', query)
        self.assertIn('(wd:Q797476 pq:P1876 "spacecraft")', query)
        self.assertIn("(wdt:P527|^wdt:P361)", query)
        self.assertIn("?value wdt:P31/wdt:P279* wd:Q40218", query)
        self.assertNotIn('"mission_status"', query)

    def test_end_time_requires_explicit_mission_termination_statement(self):
        query = (QUERIES / "mission_metadata.sparql").read_text(encoding="utf-8")
        self.assertNotIn("wdt:P582", query)
        self.assertEqual(re.findall(r'\(wd:(Q\d+) pq:(P\d+) "end_date"\)', query),
                         [("Q130210410", "P585"), ("Q130210410", "P582")])
        self.assertIn("?mission p:P793 ?event", query)
        self.assertIn("?event ps:P793 ?event_type ; ?qualifier ?value", query)
        self.assertIn("FILTER NOT EXISTS { ?event pq:P518 ?part }", query)
        self.assertIn("FILTER(?rank != wikibase:DeprecatedRank)", query)

        qid = "Q900000002"
        rows = [metadata_row(qid, "end_date", "2001-01-01T00:00:00Z"),
                metadata_row(qid, "end_date", "2001-01-01T00:00:00Z")]
        records, duplicates = extract_metadata(rows, {qid}, "2000-01-01T00:00:00+00:00")
        self.assertEqual(records[qid]["end_date"], [{"value": "2001-01-01T00:00:00Z"}])
        self.assertEqual(duplicates, 1)

    def test_multiple_spacecraft_and_destinations_with_no_mission_status(self):
        qid = "Q900000002"
        rows = [
            metadata_row(qid, "spacecraft", ENTITY + "Q900000011", "uri"),
            metadata_row(qid, "spacecraft", ENTITY + "Q900000012", "uri", "Mock vessel"),
            metadata_row(qid, "destination", ENTITY + "Q900000021", "uri"),
            metadata_row(qid, "destination", ENTITY + "Q900000022", "uri"),
            metadata_row(qid, "parent_astronomical_body", ENTITY + "Q900000023", "uri"),
            metadata_row(qid, "state_of_use", ENTITY + "Q900000031", "uri"),
        ]
        records, duplicates = extract_metadata(rows, {qid}, "2000-01-01T00:00:00+00:00")
        record = records[qid]
        self.assertEqual(len(record["spacecraft"]), 2)
        self.assertEqual(len(record["destination"]), 2)
        self.assertEqual(len(record["parent_astronomical_body"]), 1)
        self.assertEqual(len(record["state_of_use"]), 1)
        self.assertEqual(record["mission_status"], [])
        self.assertEqual(record["end_date"], [])
        self.assertEqual(duplicates, 0)

        with self.assertRaises(CollectionError):
            extract_metadata([metadata_row(qid, "mission_status", "Mock status")], {qid}, "")

    def test_429_and_timeout_retry_with_backoff(self):
        failure = HTTPError(ENDPOINT, 429, "Too Many Requests", {"Retry-After": "7"}, None)
        body = mocked_response([discovery_row("Q900000001")])
        opener = Mock(side_effect=[failure, TimeoutError("timed out"), BytesIO(body)])
        archive = Mock()
        sleep = Mock()
        client = SparqlClient(opener=opener, sleep=sleep, clock=lambda: 10, interval=2)
        self.assertEqual(client.select("SELECT * WHERE {}", archive, stage="mock"),
                         [discovery_row("Q900000001")])
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [7, 2])
        self.assertEqual(opener.call_count, 3)
        self.assertEqual(client.attempt_count, 3)
        self.assertEqual([entry["retrying"] for entry in client.request_errors], [True, True])
        request = opener.call_args.args[0]
        self.assertIn("ASTRA-KG", request.get_header("User-agent"))
        self.assertEqual(opener.call_args.kwargs["timeout"], 25)
        archive.assert_called_once_with(body)

    def test_permanent_http_error_does_not_retry(self):
        opener = Mock(side_effect=HTTPError(ENDPOINT, 403, "Forbidden", {}, None))
        client = SparqlClient(opener=opener, sleep=Mock(), interval=0)
        with self.assertRaisesRegex(CollectionError, "HTTP 403"):
            client.select("SELECT * WHERE {}", Mock(), stage="mock")
        self.assertEqual(opener.call_count, 1)

    def test_long_retry_after_does_not_retry_early(self):
        failure = HTTPError(ENDPOINT, 429, "Too Many Requests", {"Retry-After": "600"}, None)
        opener = Mock(side_effect=failure)
        client = SparqlClient(opener=opener, sleep=Mock(), interval=0)
        with self.assertRaisesRegex(CollectionError, "Retry-After exceeds"):
            client.select("SELECT * WHERE {}", Mock(), stage="mock")
        self.assertEqual(opener.call_count, 1)
        client.sleep.assert_not_called()
        self.assertEqual(retry_after_seconds("Sat, 01 Jan 2000 00:00:00 GMT"), 0)

    def test_transient_failure_exhausts_retries_and_reports_zero_observations(self):
        opener = Mock(side_effect=URLError("mock DNS failure"))
        report = self.collect_mocked(opener)
        self.assertEqual(report["mode"], "mocked")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["request_attempts"], 3)
        self.assertEqual(report["unique_missions"], 0)
        self.assertIsNone(report["field_completeness"]["mission_name"]["percent"])
        self.assertIn("mock DNS failure", report["failures"][0]["error"])
        self.assertEqual(report["raw_responses"], [])
        self.assertIsNone(report["extracted_csv"])

    def test_malformed_response_is_reported_and_archived(self):
        for body in (b"<html>mock error</html>", b'{"head": {}, "results": {"bindings": []}}',
                     b'{"head": {"vars": ["mission"]}, "results": {"bindings": [42]}}'):
            with self.subTest(body=body):
                opener = Mock(return_value=BytesIO(body))
                report = self.collect_mocked(opener)
                self.assertEqual(report["status"], "failed")
                self.assertIn("Malformed SPARQL JSON", report["failures"][0]["error"])
                self.assertEqual(len(report["raw_responses"]), 1)
                self.assertEqual(Path(report["raw_responses"][0]).read_bytes(), body)
                self.assertIsNone(report["extracted_csv"])
                self.assertEqual(opener.call_count, 1)

    def test_pagination_deduplication_csv_repeatability_and_seed_preservation(self):
        seed_dir = self.directory / "seed"
        shutil.copytree(ROOT / "tests/fixtures/synthetic_seed", seed_dir)
        seed_files = [seed_dir / f"{table}.csv"
                      for table in ("missions", "failures", "lessons", "sources", "relationships")]
        seed_hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in seed_files}
        self.assertEqual(len(seed_hashes), 5)
        requested_lunar_offsets = []

        def mock_endpoint(request, *, timeout):
            query = parse_qs(urlsplit(request.full_url).query)["query"][0]
            if "SELECT DISTINCT ?mission ?field" in query:
                qid = re.search(r"VALUES \?mission \{ wd:(Q\d+) \}", query)[1]
                return BytesIO(mocked_response([
                    metadata_row(qid, "mission_name", f"Mock mission {qid}"),
                    metadata_row(qid, "operating_agency", ENTITY + "Q900000021", "uri"),
                    metadata_row(qid, "operating_agency", ENTITY + "Q900000022", "uri"),
                ], metadata=True))
            offset = int(re.search(r"OFFSET (\d+)", query)[1])
            if "wdt:P1444 wd:Q405" in query:
                requested_lunar_offsets.append(offset)
                qid = ["Q900000001", "Q900000002", "Q900000003"][offset]
                return BytesIO(mocked_response([discovery_row(qid)]))
            if "wdt:P1444 wd:Q111" in query and not offset:
                return BytesIO(mocked_response([discovery_row("Q900000001")]))
            return BytesIO(mocked_response([]))

        first = self.collect_mocked(mock_endpoint)
        second = self.collect_mocked(mock_endpoint)
        self.assertEqual(first["status"], "completed")
        self.assertIn("mission_status", first["unsupported_fields"])
        self.assertEqual(first["unique_missions"], 3)
        self.assertEqual(first["duplicate_discovery_occurrences"], 1)
        self.assertEqual(first["field_completeness"]["operating_agency"]["percent"], 100)
        self.assertEqual(first["field_completeness"]["mission_description"],
                         {"present": 0, "missing": 3, "percent": 0.0})
        self.assertEqual(requested_lunar_offsets, [0, 1, 2, 0, 1, 2])
        self.assertNotEqual(first["extracted_csv"], second["extracted_csv"])
        for report in (first, second):
            with Path(report["extracted_csv"]).open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(tuple(reader.fieldnames), CSV_FIELDS)
                rows = list(reader)
                self.assertEqual([row["wikidata_id"] for row in rows],
                                 ["Q900000001", "Q900000002", "Q900000003"])
                self.assertEqual(len(json.loads(rows[0]["operating_agency"])), 2)
                self.assertEqual(rows[0]["mission_description"], "")
        self.assertEqual(seed_hashes, {path.name: sha256(path.read_bytes()).hexdigest()
                                       for path in seed_files})

    def test_partial_collection_keeps_completed_batches(self):
        opener = Mock(side_effect=[
            BytesIO(mocked_response([discovery_row("Q900000001")])),
            BytesIO(mocked_response([
                metadata_row("Q900000001", "mission_name", "Mock mission")
            ], metadata=True)),
            HTTPError(ENDPOINT, 503, "Unavailable", {}, None),
        ])
        client = SparqlClient(opener=opener, retries=0, interval=0)
        report = collect_missions(2, 1, client=client, raw_dir=self.directory / "raw",
                                  mode="mocked")
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["unique_missions"], 1)
        self.assertEqual(report["failures"], [{"stage": "discovery-mars", "error": "HTTP 503"}])
        self.assertTrue(Path(report["extracted_csv"]).is_file())


if __name__ == "__main__":
    unittest.main()
