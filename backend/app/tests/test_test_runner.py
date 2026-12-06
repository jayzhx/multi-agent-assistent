import unittest
from unittest.mock import MagicMock, patch

from backend.app.core.settings import Config
from backend.app.scripts import run_tests


class TestRunnerTests(unittest.TestCase):
    def test_cleanup_reconnects_to_original_database_for_success_and_failure(self):
        original_database = Config.DATABASE_NAME
        for successful in (True, False):
            with self.subTest(successful=successful):
                connections = [MagicMock() for _ in range(3)]
                for connection in connections:
                    connection.__enter__.return_value = connection
                connection_databases = []

                def connect():
                    connection_databases.append(Config.DATABASE_NAME)
                    return connections[len(connection_databases) - 1]

                result = MagicMock()
                result.wasSuccessful.return_value = successful
                with patch.object(run_tests, "get_connection", side_effect=connect), \
                     patch.object(run_tests.unittest, "TestLoader"), \
                     patch.object(run_tests.unittest, "TextTestRunner") as runner, \
                     patch("backend.app.db.checkpoints.checkpoint_saver"), \
                     patch("backend.app.db.checkpoints.close_checkpointers"), \
                     patch.object(run_tests.sys, "argv", ["run_tests"]):
                    runner.return_value.run.return_value = result
                    self.assertEqual(run_tests.main(), 0 if successful else 1)
                self.assertEqual(len(connection_databases), 3)
                self.assertEqual(connection_databases[0], original_database)
                self.assertTrue(connection_databases[1].startswith("travel_test_"))
                self.assertEqual(connection_databases[2], original_database)
                self.assertEqual(Config.DATABASE_NAME, original_database)
                self.assertEqual(connections[0].execute.call_count, 1)
                self.assertTrue(connections[2].autocommit)
                self.assertIn("DROP DATABASE", str(connections[2].execute.call_args.args[0]))
