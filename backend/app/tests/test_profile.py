import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

# 个人信息测试不调用模型或向量服务。
with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.api.main import app

from backend.app.core.auth_manager import authenticate_user, create_auth_token, create_user, get_user_by_id
from backend.app.db.database import get_connection


class ProfileTests(unittest.TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex[:10]
        self.user = create_user(f"profile-{suffix}", "original-password")
        self.other = create_user(f"other-{suffix}", "other-password")
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))

    def tearDown(self):
        ids = [self.user["id"], self.other["id"]]
        with get_connection() as connection:
            connection.execute("DELETE FROM user_sessions WHERE user_id = ANY(%s)", (ids,))
            connection.execute("DELETE FROM users WHERE id = ANY(%s)", (ids,))

    def test_profile_endpoints_require_login(self):
        client = TestClient(app)
        self.assertEqual(client.patch("/auth/profile", json={"username": "updated"}).status_code, 401)
        self.assertEqual(client.post("/auth/password", json={
            "current_password": "original-password", "new_password": "updated-password",
        }).status_code, 401)

    def test_update_username_only_changes_current_account(self):
        username = self.user["username"] + "-updated"
        response = self.client.patch("/auth/profile", json={"username": f"  {username}  "})
        self.assertEqual(response.status_code, 200, response.text)
        user = response.json()["user"]
        self.assertEqual(user["username"], username)
        self.assertEqual(user["id"], self.user["id"])
        self.assertEqual((user["roles"], user["status"]), (2, 1))
        self.assertNotIn("password", user)
        self.assertEqual(self.client.get("/auth/me").json()["user"]["username"], username)
        self.assertEqual(get_user_by_id(self.other["id"])["username"], self.other["username"])

    def test_duplicate_username_does_not_change_account(self):
        response = self.client.patch("/auth/profile", json={"username": self.other["username"]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("用户名已存在", response.json()["error"])
        self.assertEqual(get_user_by_id(self.user["id"])["username"], self.user["username"])

    def test_invalid_username_and_permission_changes_are_rejected(self):
        payloads = [
            {"username": "   "}, {"username": "x" * 81},
            {"username": "updated", "roles": 1},
            {"username": "updated", "status": 2},
            {"username": "updated", "id": self.other["id"]},
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.patch("/auth/profile", json=payload).status_code, 422)
        self.assertEqual(get_user_by_id(self.user["id"])["roles"], 2)

    def test_password_change_checks_current_password_and_stores_hash(self):
        response = self.client.post("/auth/password", json={
            "current_password": "original-password", "new_password": "updated-password",
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"success": True})
        self.assertIsNone(authenticate_user(self.user["username"], "original-password"))
        self.assertEqual(authenticate_user(self.user["username"], "updated-password")["id"], self.user["id"])
        self.assertIsNotNone(authenticate_user(self.other["username"], "other-password"))
        with get_connection() as connection:
            password = connection.execute("SELECT password FROM users WHERE id=%s", (self.user["id"],)).fetchone()[0]
        self.assertNotEqual(password, "updated-password")

    def test_wrong_current_password_does_not_change_password(self):
        response = self.client.post("/auth/password", json={
            "current_password": "wrong-password", "new_password": "updated-password",
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "当前密码不正确。")
        self.assertIsNotNone(authenticate_user(self.user["username"], "original-password"))

    def test_short_new_password_is_rejected(self):
        response = self.client.post("/auth/password", json={
            "current_password": "original-password", "new_password": "short",
        })
        self.assertEqual(response.status_code, 422)
        self.assertIsNotNone(authenticate_user(self.user["username"], "original-password"))

    def test_admin_can_manage_own_profile_without_changing_role(self):
        with get_connection() as connection:
            connection.execute("UPDATE users SET roles=1 WHERE id=%s", (self.user["id"],))
        response = self.client.patch("/auth/profile", json={"username": self.user["username"] + "-admin"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["roles"], 1)
