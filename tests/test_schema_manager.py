from unittest import TestCase
from unittest.mock import MagicMock

from knowledge_graph.schema_manager import definitions, initialize
from pipeline.integration.graph_schema import load_schema


class SchemaManagerTests(TestCase):
    def test_community_schema_and_repeat(self):
        schema = load_schema()
        expected = list(definitions(schema))
        self.assertEqual(sum("REQUIRE r.edge_id IS UNIQUE" in query for _, _, query in expected),
                         len(schema["relationships"]))
        self.assertTrue(all("IF NOT EXISTS" in query for _, _, query in expected))
        constraints, indexes = [], []
        for name, (kind, entity, label, prop), _ in expected:
            row = dict(name=name, type=kind, entityType=entity, labelsOrTypes=[label], properties=[prop])
            if kind != "RANGE":
                constraints.append(row)
            indexes.append(dict(row, type="RANGE", state="ONLINE"))
        baseline = dict(constraints=[], indexes=[])
        deployed = dict(constraints=constraints, indexes=indexes)
        connection = MagicMock()
        connection.execute_read.side_effect = [baseline, None, dict(deployed), deployed, None, dict(deployed)]
        self.assertEqual(len(initialize(connection, schema)["created_constraints"]), len(constraints))
        self.assertEqual(initialize(connection, schema)["created_indexes"], [])
        self.assertEqual(connection.execute_write.call_count, 2 * len(expected))

    def test_conflicting_reserved_name_is_rejected(self):
        connection = MagicMock()
        connection.execute_read.return_value = dict(indexes=[{
            "name": "astrakg_node_id", "type": "RANGE", "entityType": "NODE",
            "labelsOrTypes": ["Other"], "properties": ["another"]}], constraints=[])
        with self.assertRaisesRegex(ValueError, "reserved name"):
            initialize(connection, load_schema())
        connection.execute_write.assert_not_called()

    def test_aura_uniqueness_type_names_are_equivalent(self):
        schema = load_schema()
        constraints, indexes = [], []
        names = {"UNIQUENESS": "NODE_PROPERTY_UNIQUENESS",
                 "RELATIONSHIP_UNIQUENESS": "RELATIONSHIP_PROPERTY_UNIQUENESS"}
        for name, (kind, entity, label, prop), _ in definitions(schema):
            row = dict(name=name, type=names.get(kind, kind), entityType=entity,
                       labelsOrTypes=[label], properties=[prop])
            if kind != "RANGE":
                constraints.append(row)
            indexes.append(dict(row, type="RANGE", state="ONLINE"))
        inventory = dict(constraints=constraints, indexes=indexes)
        connection = MagicMock()
        connection.execute_read.side_effect = [inventory, None, inventory]
        result = initialize(connection, schema)
        self.assertEqual(result["created_constraints"], [])
        self.assertEqual(result["created_indexes"], [])
