import unittest
import uuid

from backend.app.db.database import get_connection
from backend.app.core.auth_manager import create_user
from backend.app.db.user_data_manager import (
    add_operation_log,
    claim_pending_action,
    get_operation_log,
    get_pending_action,
    get_user_session,
    get_user_sessions,
    resolve_pending_action,
    session_belongs_to_user,
    set_pending_action,
    sync_session_identity,
    update_user_chat_history,
)


class PostgreSQLSessionStorageTests(unittest.TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex[:10]
        self.user = create_user(f"session-flow-{suffix}", "test-password")
        self.session_id = f"test-session-{self.user['id']}"
        self.config = {
            "thread_id": self.session_id,
            "passenger_id": self.user["passenger_id"],
            "user_id": self.user["id"],
        }

    def tearDown(self):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM user_sessions WHERE session_id = %s", (self.session_id,))
                cursor.execute("DELETE FROM users WHERE id = %s", (self.user["id"],))

    def test_chat_history_and_logs_are_stored_in_postgresql(self):
        sync_session_identity(self.session_id, self.user, self.config)
        update_user_chat_history(self.session_id, "查询订单", "当前有一张订单")
        add_operation_log(self.session_id, {
            "type": "tool_result",
            "title": "订单查询",
            "content": "返回一张订单",
        })

        session = get_user_session(self.session_id)

        self.assertEqual(session["chat_history"][0]["user_message"], "查询订单")
        self.assertEqual(session["config"]["user_id"], self.user["id"])
        self.assertEqual(get_operation_log(self.session_id)[0]["title"], "订单查询")

    def test_pending_action_is_claimed_and_resolved_once(self):
        sync_session_identity(self.session_id, self.user, self.config)
        action = {"tool_calls": [{"id": "call-1", "name": "book_hotel", "args": {"hotel_id": 1}}]}
        set_pending_action(self.session_id, action)

        stored = get_pending_action(self.session_id)
        self.assertEqual(stored["tool_calls"], action["tool_calls"])
        self.assertTrue(stored["request_id"])
        self.assertEqual(claim_pending_action(self.session_id), stored)
        self.assertIsNone(claim_pending_action(self.session_id))

        resolve_pending_action(self.session_id, "approve")
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT status, decision FROM pending_actions WHERE session_id = %s",
                    (self.session_id,),
                )
                status, decision = cursor.fetchone()
        self.assertEqual(status, "approved")
        self.assertEqual(decision, "approve")

    def test_each_reply_keeps_its_own_flow_after_reload(self):
        sync_session_identity(self.session_id, self.user, self.config)
        first_steps = [{"id": "first", "title": "检查出行需求", "status": "completed"}]
        second_steps = [{"id": "second", "title": "查询航班", "status": "completed"}]
        update_user_chat_history(self.session_id, "查询", "结果", steps=first_steps)
        update_user_chat_history(self.session_id, "查询", "结果", steps=second_steps)
        history = get_user_session(self.session_id)["chat_history"]
        self.assertEqual(history[0]["steps"], first_steps)
        self.assertEqual(history[1]["steps"], second_steps)

    def test_multiple_sessions_are_listed_and_isolated(self):
        second_session_id = f"{self.session_id}-second"
        second_config = {**self.config, "thread_id": second_session_id}
        sync_session_identity(self.session_id, self.user, self.config)
        sync_session_identity(second_session_id, self.user, second_config)
        update_user_chat_history(self.session_id, "查询宝安酒店", "找到一家酒店")
        update_user_chat_history(second_session_id, "查询深圳航班", "找到两个航班")

        sessions = get_user_sessions(self.user["id"])

        self.assertEqual({item["session_id"] for item in sessions}, {
            self.session_id,
            second_session_id,
        })
        self.assertEqual(
            {item["title"] for item in sessions},
            {"查询宝安酒店", "查询深圳航班"},
        )
        self.assertEqual(get_user_session(self.session_id)["chat_history"][0]["user_message"], "查询宝安酒店")
        self.assertEqual(get_user_session(second_session_id)["chat_history"][0]["user_message"], "查询深圳航班")
        self.assertTrue(session_belongs_to_user(second_session_id, self.user["id"]))

    def test_restored_session_uses_current_owner_identity(self):
        sync_session_identity(self.session_id, self.user, {
            **self.config, "passenger_id": "P-LEGACY", "user_id": 999999,
        })
        config = get_user_session(self.session_id)["config"]
        self.assertEqual(config["user_id"], self.user["id"])
        self.assertEqual(config["passenger_id"], f"user-{self.user['id']}")


if __name__ == "__main__":
    unittest.main()
