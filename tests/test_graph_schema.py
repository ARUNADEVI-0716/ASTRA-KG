import json
import unittest

from pipeline.integration.graph_schema import load_schema, SCHEMA_PATH, stable_id


class GraphSchemaTests(unittest.TestCase):
    def test_version_labels_and_relationships(self):
        schema = load_schema()
        self.assertEqual(schema, json.loads(SCHEMA_PATH.read_text(encoding="utf8")))
        self.assertRegex(schema["schema_version"], r"^\d+\.\d+\.\d+$")
        self.assertIn("Recommendation", schema["node_labels"])
        for rule in schema["relationships"].values():
            self.assertTrue(set(rule["source"] + rule["target"]) <= set(schema["node_labels"]))
        self.assertEqual(schema["relationships"]["SUPPORTED_BY"]["partitions"], ["candidate"])

    def test_stable_ids_are_namespaced(self):
        self.assertEqual(stable_id("node", "a"), stable_id("node", "a"))
        self.assertNotEqual(stable_id("node", "a"), stable_id("edge", "a"))
        self.assertNotEqual(stable_id("node", "ab", "c"), stable_id("node", "a", "bc"))
