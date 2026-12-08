import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipeline.integration.entity_resolver import Record, decision, resolve, run
from pipeline.integration.normalization import agency, name, vehicle


class ResolutionTests(unittest.TestCase):
    def test_reference_metrics(self):
        fixture = Path(__file__).with_name("fixtures") / "entity_resolution_reference.json"
        cases = json.loads(fixture.read_text(encoding="utf-8-sig"))["cases"]
        counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        for case in cases:
            dates = tuple(case.get("dates", ()))
            a = Record("a", "a", case["left"], dates=dates)
            b = Record("b", "b", case["right"], case.get("right_type", "mission"),
                       dates=dates, grouped=case.get("grouped", False))
            aliases = {frozenset((name(a.label), name(b.label))): "urn:synthetic:alias"} if case.get("alias") else {}
            result = decision(a, b, aliases)
            predicted = bool(result and result["status"] == "Matched")
            if case["label"] == "ambiguous":
                self.assertEqual(result["status"], "Possible match")
                continue
            actual = case["label"] == "same"
            counts[{(True, True): "tp", (True, False): "fp",
                    (False, True): "fn", (False, False): "tn"}[predicted, actual]] += 1
        self.assertEqual(counts, {"tp": 2, "fp": 0, "fn": 1, "tn": 3})

    def test_identity_constraints_and_normalization(self):
        self.assertEqual(name(" Ａstra–２ "), "astra 2")
        self.assertNotEqual(name("CryoSat-1"), name("CryoSat-2"))
        self.assertEqual(agency("European Space Agency"), "esa")
        self.assertEqual(vehicle("GSLV Mk III"), "lvm 3")
        left = Record("a", "x", "Example probe", identifier="Q123")
        right = Record("b", "y", "Unrelated label", identifier="Q123")
        self.assertEqual(decision(left, right, {})["matching_method"], "stable_identifier")
        collaborative = Record("c", "y", "Example probe", agencies=("esa", "jaxa"))
        self.assertEqual(decision(left, collaborative, {})["status"], "Matched")

    def test_transitive_merge_is_blocked_and_order_is_stable(self):
        a = Record("a", "x", "Example Survey", dates=("2030-01-01",))
        b = Record("b", "y", "Example Survey")
        c = Record("c", "z", "Example Survey", dates=("2030-01-02",))
        result = resolve([a, b, c])
        self.assertEqual(result, resolve([c, a, b]))
        _, mapping, candidates = result
        self.assertEqual(mapping["a"], mapping["b"])
        self.assertNotEqual(mapping["a"], mapping["c"])
        self.assertTrue(any("transitive" in row["rationale"] for row in candidates))

    def test_cli_outputs_and_provenance_from_synthetic_data(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            missions = root / "missions.csv"
            missions.write_text("mission_id,name,agency,type,source_ids\nM1,Example Survey,ESA,Orbiter,S1\n")
            (root / "sources.csv").write_text("source_id,url\nS1,https://example.org/report\n")
            report = run(root, root, root / "out", root / "reports")
            self.assertEqual(report["input_counts"]["seed"], 1)
            with (root / "out/canonical_entities.csv").open(newline="") as stream:
                ids = {row["canonical_entity_id"] for row in csv.DictReader(stream)}
            with (root / "out/entity_source_mapping.csv").open(newline="") as stream:
                for row in csv.DictReader(stream):
                    self.assertIn(row["canonical_entity_id"], ids)
            observation = json.loads((root / "out/entity_observations.jsonl").read_text())
            self.assertEqual(observation["source_urls"], ["https://example.org/report"])
            self.assertEqual(observation["original"]["name"], "Example Survey")
            self.assertEqual(run(root, root, root / "out", root / "reports"), report)
