from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from pipeline.integration.import_public_graph import stage, staging_config, verified_release


class PublicReleaseTests(TestCase):
    def test_checked_in_snapshot_is_exact(self):
        snapshot = verified_release(Path(__file__).resolve().parents[1] / "data/public_graph")
        self.assertEqual((490, 267), (len(snapshot.graph.nodes), len(snapshot.graph.edges)))

    def test_staging_refuses_an_unexpected_nonempty_database(self):
        connection = Mock()
        connection.execute_read.return_value = ([{}], [])
        with patch("pipeline.integration.import_public_graph.verify", return_value={"status": "failed"}), \
             patch("pipeline.integration.import_public_graph.import_graph") as importer:
            with self.assertRaisesRegex(ValueError, "empty database"):
                stage(connection, Mock())
            importer.assert_not_called()

    def test_staging_repeat_is_read_only(self):
        connection = Mock()
        connection.execute_read.return_value = ([{}], [])
        with patch("pipeline.integration.import_public_graph.verify", return_value={"status": "passed"}), \
             patch("pipeline.integration.import_public_graph.import_graph") as importer:
            self.assertIn("no writes", stage(connection, Mock()))
            importer.assert_not_called()

    def test_staging_rejects_wrong_host_and_configuration_file(self):
        with self.assertRaisesRegex(ValueError, "dedicated"):
            staging_config(Path(".env.aura"), "example.databases.neo4j.io")
        with patch("pipeline.integration.import_public_graph.aura_config") as config:
            config.return_value.uri = "neo4j+s://other.databases.neo4j.io"
            with self.assertRaisesRegex(ValueError, "does not match"):
                staging_config(Path(".env.aura-m10"), "example.databases.neo4j.io")
