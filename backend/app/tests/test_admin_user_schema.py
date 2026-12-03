import unittest

from pydantic import ValidationError

from backend.app.admin.schemas import UserUpdate


class AdminUserSchemaTests(unittest.TestCase):
    def test_user_status_and_role_accept_database_numbers(self):
        payload = UserUpdate(status=1, roles=2)
        self.assertEqual(payload.model_dump(), {"status": 1, "roles": 2, "reason": ""})

    def test_user_status_and_role_reject_legacy_values(self):
        for data in ({"status": "active"}, {"roles": ["admin"]}, {"status": 3}, {"roles": 0}):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                UserUpdate.model_validate(data)
