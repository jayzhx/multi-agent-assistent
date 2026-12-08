import importlib
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from itsdangerous import URLSafeSerializer

from backend.app.core import auth_manager


class SchemaAuthTests(unittest.TestCase):
    def test_independent_auth_key_rejects_legacy_signatures(self):
        try:
            with patch.dict(os.environ, {
                "AUTH_SIGNING_KEY": "production-auth-test-key",
                "WEB_APP_SECRET_KEY": "existing-approval-test-key",
            }):
                importlib.reload(auth_manager)
                user = {"id": 17, "status": 1}
                legacy_token = URLSafeSerializer(
                    "existing-approval-test-key", salt="travel-auth",
                ).dumps({"user_id": 17})
                with patch.object(auth_manager, "get_user_by_id", return_value=user) as lookup:
                    self.assertIsNone(auth_manager.get_user_from_token(legacy_token))
                    lookup.assert_not_called()
                    self.assertEqual(
                        auth_manager.get_user_from_token(auth_manager.create_auth_token(17)), user,
                    )
                self.assertEqual(os.environ["WEB_APP_SECRET_KEY"], "existing-approval-test-key")
        finally:
            importlib.reload(auth_manager)

    def test_empty_auth_key_preserves_existing_signing_configuration(self):
        try:
            with patch.dict(os.environ, {
                "AUTH_SIGNING_KEY": "", "WEB_APP_SECRET_KEY": "existing-auth-test-key",
            }):
                importlib.reload(auth_manager)
                payload = URLSafeSerializer("existing-auth-test-key", salt="travel-auth").loads(
                    auth_manager.create_auth_token(17),
                )
                self.assertEqual(payload, {"user_id": 17})
        finally:
            importlib.reload(auth_manager)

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
