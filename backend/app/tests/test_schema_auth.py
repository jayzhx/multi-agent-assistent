import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from backend.app.core import auth_manager


class SchemaAuthTests(unittest.TestCase):
    def test_user_uses_numeric_permissions_and_new_creation_time(self):
        created_time = datetime(2026, 12, 1, tzinfo=timezone.utc)
        user = auth_manager.row_to_user({
            "id": 17, "username": "schema-user", "status": 1,
            "roles": 2, "created_time": created_time,
        })
        self.assertEqual(user["status"], 1)
        self.assertEqual(user["roles"], 2)
        self.assertEqual(user["created_time"], created_time.isoformat())
        self.assertEqual(user["passenger_id"], "user-17")
        self.assertNotIn("password", user)

    def test_authentication_reads_hashed_password_from_password_column(self):
        connection = MagicMock()
        connection.cursor.return_value.fetchone.return_value = {
            "id": 17, "username": "schema-user", "status": 1, "roles": 2,
            "created_time": datetime.now(timezone.utc),
            "password": auth_manager.hash_password("test-password"),
        }
        with patch.object(auth_manager, "get_connection", return_value=connection):
            user = auth_manager.authenticate_user("schema-user", "test-password")
        self.assertIsNotNone(user)
        self.assertNotIn("password", user)

    def test_disabled_numeric_account_is_rejected(self):
        connection = MagicMock()
        connection.cursor.return_value.fetchone.return_value = {
            "id": 17, "username": "schema-user", "status": 2, "roles": 1,
            "created_time": datetime.now(timezone.utc),
            "password": auth_manager.hash_password("test-password"),
        }
        with patch.object(auth_manager, "get_connection", return_value=connection):
            self.assertIsNone(auth_manager.authenticate_user("schema-user", "test-password"))
