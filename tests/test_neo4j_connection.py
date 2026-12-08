from unittest.mock import MagicMock
import unittest

from knowledge_graph.config import Neo4jConfig
from knowledge_graph.connection import DatabaseError, Neo4jConnection


class AuthError(Exception):
    pass


class ServiceUnavailable(Exception):
    pass


class WrongDatabase(Exception):
    code = "Neo.ClientError.Database.DatabaseNotFound"


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.config = Neo4jConfig("bolt://localhost:7687", "neo4j", "fake-secret", "neo4j")
        self.factory = MagicMock()
        self.driver = self.factory.return_value

    def test_driver_and_managed_session_lifetime(self):
        connection = Neo4jConnection(self.config, driver_factory=self.factory)
        self.factory.assert_not_called()
        with connection:
            connection.verify_connectivity()
            self.driver.verify_connectivity.assert_called_once()
            operation = lambda tx, value: value
            session = self.driver.session.return_value.__enter__.return_value
            connection.execute_read(operation, 1)
            session.execute_read.assert_called_once_with(operation, 1)
            connection.execute_write(operation, 2)
            session.execute_write.assert_called_once_with(operation, 2)
            self.driver.session.assert_called_with(database="neo4j")
            self.assertEqual(self.driver.session.return_value.__exit__.call_count, 2)
        self.driver.close.assert_called_once()
        self.assertEqual(self.factory.call_args.kwargs["connection_timeout"], 5.0)
        self.assertEqual(self.factory.call_args.kwargs["auth"], ("neo4j", "fake-secret"))

    def test_errors_redacted_and_session_closed(self):
        for original, category in ((AuthError, "authentication"), (ServiceUnavailable, "unavailable"),
                                   (TimeoutError, "timeout"), (WrongDatabase, "database_not_found")):
            with self.subTest(category=category):
                session = self.driver.session.return_value.__enter__.return_value
                session.execute_read.side_effect = original("fake-secret")
                with self.assertRaises(DatabaseError) as failure, Neo4jConnection(
                        self.config, driver_factory=self.factory) as connection:
                    connection.execute_read(lambda tx: 1)
                self.assertEqual(failure.exception.category, category)
                self.assertNotIn("fake-secret", str(failure.exception))
                self.assertTrue(failure.exception.__suppress_context__)
                self.assertTrue(self.driver.session.return_value.__exit__.called)
                self.assertTrue(self.driver.close.called)
