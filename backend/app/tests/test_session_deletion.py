import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection
from backend.app.db.user_data_manager import (
    add_operation_log,
    get_user_sessions,
    set_pending_action,
    sync_session_identity,
    update_user_chat_history,
)

# 删除回归不依赖外部向量服务。
with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.api.main import app


class SessionDeletionTests(unittest.TestCase):
    def setUp(self):
        self.user = create_user(f"session-delete-{uuid4().hex}", "test-password")
        self.session_id = f"session-delete-{uuid4().hex}"
        sync_session_identity(self.session_id, self.user, {"thread_id": self.session_id})
        update_user_chat_history(self.session_id, "待删除的会话", "历史回复")
        self.client = TestClient(app, cookies={
            "auth_token": create_auth_token(self.user["id"]), "session_id": self.session_id,
        })
        self.addCleanup(self.client.close)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        with get_connection() as connection:
            connection.execute("DELETE FROM graph_checkpoints WHERE thread_id=%s", (self.session_id,))
            connection.execute("DELETE FROM users WHERE id=%s", (self.user["id"],))

    def test_delete_removes_history_and_graph_state_and_refresh_cannot_restore_it(self):
        add_operation_log(self.session_id, {"type": "response_trace", "title": "历史流程", "content": "{}"})
        with get_connection() as connection:
            connection.execute("INSERT INTO graph_checkpoints (thread_id, checkpoint_id) VALUES (%s, 'delete-test')",
                               (self.session_id,))
        response = self.client.delete(f"/sessions/{self.session_id}")
        self.assertEqual(response.status_code, 200, response.text)
        for table, column in (("user_sessions", "session_id"), ("chat_history", "session_id"),
                              ("graph_checkpoints", "thread_id")):
            with get_connection() as connection:
                count = connection.execute(f"SELECT count(*) FROM {table} WHERE {column}=%s",
                                           (self.session_id,)).fetchone()[0]
            self.assertEqual(count, 0, table)
        with get_connection() as connection:
            count = connection.execute("SELECT count(*) FROM operation_log WHERE log_type='response_trace' AND title='历史流程'").fetchone()[0]
        self.assertEqual(count, 0)
        self.assertNotEqual(self.client.get("/session").json()["session_id"], self.session_id)
        self.assertEqual(self.client.post(f"/sessions/{self.session_id}/activate").status_code, 404)

    def test_delete_current_selects_remaining_session(self):
        other_id = f"{self.session_id}-remaining"
        sync_session_identity(other_id, self.user, {"thread_id": other_id})
        self.assertEqual(self.client.delete(f"/sessions/{self.session_id}").status_code, 200)
        self.assertEqual(self.client.get("/session").json()["session_id"], other_id)

    def test_delete_inactive_keeps_current_session(self):
        other_id = f"{self.session_id}-remaining"
        sync_session_identity(other_id, self.user, {"thread_id": other_id})
        self.assertEqual(self.client.delete(f"/sessions/{other_id}").status_code, 200)
        self.assertEqual(self.client.get("/session").json()["session_id"], self.session_id)

    def test_delete_requires_login_and_ownership(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.delete(f"/sessions/{self.session_id}").status_code, 401)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        self.assertEqual(self.client.delete("/sessions/missing-session").status_code, 404)
        with get_connection() as connection:
            connection.execute("UPDATE user_sessions SET user_id=NULL WHERE session_id=%s", (self.session_id,))
        self.assertEqual(self.client.delete(f"/sessions/{self.session_id}").status_code, 404)
        with get_connection() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM chat_history WHERE session_id=%s",
                                                (self.session_id,)).fetchone()[0], 1)
            connection.execute("DELETE FROM user_sessions WHERE session_id=%s", (self.session_id,))

    def test_unfinished_approval_is_preserved(self):
        set_pending_action(self.session_id, {"tool_calls": [{"id": "pending-test", "name": "book_hotel", "args": {}}]})
        for status in ("pending", "processing"):
            with get_connection() as connection:
                connection.execute("UPDATE pending_actions SET status=%s WHERE session_id=%s", (status, self.session_id))
            response = self.client.delete(f"/sessions/{self.session_id}")
            self.assertEqual(response.status_code, 409, response.text)
            self.assertEqual(len(get_user_sessions(self.user["id"])), 1)

    def test_busy_session_cannot_be_deleted(self):
        with get_connection() as connection:
            connection.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", ("graph-session:" + self.session_id,))
            response = self.client.delete(f"/sessions/{self.session_id}")
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(len(get_user_sessions(self.user["id"])), 1)


if __name__ == "__main__":
    unittest.main()
