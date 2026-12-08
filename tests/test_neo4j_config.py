from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from knowledge_graph.config import ConfigError, Neo4jConfig, load_config


class ConfigTests(unittest.TestCase):
    def test_env_and_overrides(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text("NEO4J_URI=bolt://localhost:7687\nNEO4J_USERNAME=neo4j\n"
                            "NEO4J_PASSWORD=' synthetic # value '\nNEO4J_DATABASE=neo4j\n", encoding="utf8")
            config = load_config(path, {"NEO4J_DATABASE": "test-database"})
        self.assertEqual(config.database, "test-database")
        self.assertEqual(config.password, " synthetic # value ")
        self.assertNotIn(config.password, repr(config))
        self.assertTrue(config.is_local)

    def test_missing_password_and_invalid_uri_redact_values(self):
        with self.assertRaisesRegex(ConfigError, "NEO4J_PASSWORD"):
            load_config(None, {"NEO4J_URI": "bolt://localhost", "NEO4J_USERNAME": "neo4j", "NEO4J_DATABASE": "neo4j"})
        for uri in ("http://localhost:7474", "bolt://neo4j:fake-secret@localhost:7687",
                    "bolt://localhost:99999", "bolt://localhost/neo4j", "bolt://", "bolt://localhost:0"):
            with self.subTest(uri=uri), self.assertRaises(ConfigError) as err:
                Neo4jConfig(uri, "neo4j", "fake-secret", "neo4j")
            self.assertNotIn("fake-secret", str(err.exception))

    def test_smoke_loopback_scope_excludes_routing_and_remote(self):
        for uri in ("neo4j://localhost:7687", "bolt+s://example.org:7687"):
            self.assertFalse(Neo4jConfig(uri, "neo4j", "fake-secret", "neo4j").is_local)
