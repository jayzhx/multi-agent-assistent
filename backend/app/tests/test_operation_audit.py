import json
import unittest
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from backend.app.api.main import app
from backend.app.admin.storage import audit
from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection
from backend.app.db.user_data_manager import add_operation_log, sync_session_identity


class OperationAuditTests(unittest.TestCase):
    def setUp(self):
        self.suffix = uuid.uuid4().hex[:10]
        self.user = create_user(f"audit-test-{self.suffix}", "test-password")
        self.session_id = f"audit-session-{self.suffix}"
        self.request_ids = []
        self.resources = []
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles=1 WHERE id=%s", (self.user["id"],))
        sync_session_identity(self.session_id, self.user, {})
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM operation_log WHERE actor_id=%s OR request_id=ANY(%s) OR session_id=%s",
                         (self.user["id"], self.request_ids, self.session_id))
            conn.execute("DELETE FROM config_resources WHERE id=ANY(%s)", (self.resources,))
            conn.execute("DELETE FROM user_sessions WHERE session_id=%s OR user_id=%s", (self.session_id, self.user["id"]))
            conn.execute("DELETE FROM users WHERE id=%s", (self.user["id"],))

    def request(self, method, path, **kwargs):
        response = self.client.request(method, path, **kwargs)
        if response.headers.get("x-request-id"):
            self.request_ids.append(response.headers["x-request-id"])
        return response

    def event(self, *, log_type="audit", action="update", result="success", created_time=None, details=None):
        with get_connection() as conn:
            return conn.execute("""INSERT INTO operation_log
                (actor_id,log_type,title,action,target_type,target_id,result,created_time,details)
                VALUES (%s,%s,'测试操作',%s,'settings',%s,%s,COALESCE(%s,CURRENT_TIMESTAMP),%s) RETURNING id""",
                (self.user["id"], log_type, action, self.suffix, result, created_time, Jsonb(details or {}))).fetchone()[0]

    def test_list_and_detail_include_successful_read_tools_and_exclude_conversation_content(self):
        kept = self.event()
        hidden = [self.event(log_type=kind) for kind in ("user_input", "ai_response", "response_trace", "tool_result")]
        with get_connection() as conn:
            for result in ("success", "failed"):
                audit(conn, self.user["id"], "invoke_tool", "tools", "search_faq", result=result)
        response = self.request("GET", "/admin/audit", params={"actor_id": self.user["id"]})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["pagination"]["total"], 3)
        self.assertEqual(data["summary"], {"total": 3, "success": 2, "failed": 1})
        self.assertIn(kept, [item["id"] for item in data["items"]])
        for event_id in hidden:
            self.assertEqual(self.request("GET", f"/admin/audit/{event_id}").status_code, 404)

    def test_list_orders_by_occurrence_and_pages_after_filtering(self):
        newest = self.event(created_time=datetime(2026, 12, 7, 9, tzinfo=timezone.utc))
        self.event(created_time=datetime(2026, 12, 7, 8, tzinfo=timezone.utc), result="failed")
        response = self.request("GET", "/admin/audit", params={"actor_id": self.user["id"], "page_size": 1})
        self.assertEqual(response.json()["items"][0]["id"], newest)
        self.assertEqual(response.json()["pagination"]["total"], 2)

    def test_beijing_date_bounds_include_midnight_and_exclude_next_day(self):
        self.event(created_time=datetime(2026, 12, 6, 15, 59, 59, tzinfo=timezone.utc))
        start = self.event(created_time=datetime(2026, 12, 6, 16, tzinfo=timezone.utc))
        end = self.event(created_time=datetime(2026, 12, 7, 15, 59, 59, tzinfo=timezone.utc))
        self.event(created_time=datetime(2026, 12, 7, 16, tzinfo=timezone.utc))
        response = self.request("GET", "/admin/audit", params={"actor_id": self.user["id"],
                                "date_from": "2026-12-07", "date_to": "2026-12-07"})
        self.assertEqual([item["id"] for item in response.json()["items"]], [end, start])
        invalid = self.request("GET", "/admin/audit", params={"date_from": "2026-12-08", "date_to": "2026-12-07"})
        self.assertEqual(invalid.status_code, 422)

    def test_keyword_search_and_actor_snapshot(self):
        self.event(details={"actor_name": "历史操作员", "category": "configuration"})
        response = self.request("GET", "/admin/audit", params={"actor_id": self.user["id"], "q": "历史操作员"})
        self.assertEqual(response.json()["pagination"]["total"], 1)
        self.assertEqual(response.json()["items"][0]["actor_name"], "历史操作员")

    def test_existing_business_audit_gets_request_context_without_duplicate(self):
        resource_id = f"audit-setting-{self.suffix}"
        self.resources.append(resource_id)
        response = self.request("POST", "/admin/settings", json={"id": resource_id, "kind": "integration",
                                "name": "审计测试集成", "secret": "must-not-leak", "enabled": False})
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection(rows_as_dict=True) as conn:
            rows = conn.execute("SELECT * FROM operation_log WHERE actor_id=%s AND target_id=%s",
                                (self.user["id"], resource_id)).fetchall()
        self.assertEqual(len(rows), 1)
        event = rows[0]
        self.assertEqual(event["details"].get("actor_name"), self.user["username"])
        self.assertEqual(event["details"].get("method"), "POST")
        self.assertEqual(event["details"].get("path"), "/admin/settings")
        self.assertEqual(event["details"].get("status_code"), 200)
        self.assertIsInstance(event["details"].get("duration_ms"), int)
        self.assertEqual(event["request_id"], response.headers.get("x-request-id"))
        self.assertNotIn("must-not-leak", json.dumps(event, default=str))

    def test_login_logout_and_failed_mutations_are_recorded(self):
        self.client.cookies.clear()
        response = self.request("POST", "/auth/login", json={"username": self.user["username"], "password": "test-password"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.request("POST", "/auth/logout").status_code, 200)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        failure = self.request("PATCH", "/auth/profile", json={"username": ""})
        self.assertEqual(failure.status_code, 422)
        with get_connection(rows_as_dict=True) as conn:
            rows = conn.execute("SELECT * FROM operation_log WHERE actor_id=%s", (self.user["id"],)).fetchall()
        events = {row["action"]: row for row in rows}
        self.assertIn("login", events)
        self.assertIn("logout", events)
        self.assertIn("update_profile", events)
        self.assertEqual(events["update_profile"]["result"], "failed")
        self.assertEqual(events["update_profile"]["details"]["status_code"], 422)
        self.assertNotIn("test-password", json.dumps(rows, default=str))

    def test_new_session_operations_are_recorded_but_polling_is_not(self):
        response = self.request("POST", "/sessions")
        self.assertEqual(response.status_code, 200, response.text)
        session_id = response.json()["session_id"]
        self.addCleanup(self.remove_session, session_id)
        for path in ("/admin/me", "/session", "/operation-log", "/admin/audit"):
            self.request("GET", path)
        with get_connection(rows_as_dict=True) as conn:
            rows = conn.execute("SELECT * FROM operation_log WHERE actor_id=%s", (self.user["id"],)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"], "create_session")
        self.assertEqual(rows[0]["target_type"], "sessions")

    def test_travel_planning_and_route_requests_are_recorded_for_the_logged_in_user(self):
        from backend.app.core.settings import Config

        with patch.multiple(Config, AMAP_API_KEY="test-key"):
            with patch("backend.app.api.route_planning.plan_route", new=AsyncMock(return_value={"routes": []})):
                route = self.request("POST", "/route-planning/routes", json={
                    "origin_id": "origin", "destination_id": "destination", "mode": "driving",
                })
            with patch("backend.app.api.travel_planning.generate_plan", new=AsyncMock(return_value={"title": "测试方案"})):
                plan = self.request("POST", "/travel-planning/plans", json={
                    "origin": "广州", "destination": "深圳", "days": 1, "traveler_count": 1, "budget": 1000,
                })

        self.assertEqual(route.status_code, 200, route.text)
        self.assertEqual(plan.status_code, 200, plan.text)
        with get_connection(rows_as_dict=True) as conn:
            events = conn.execute("SELECT action,target_type,result,actor_id FROM operation_log WHERE request_id=ANY(%s)",
                                  ([route.headers["x-request-id"], plan.headers["x-request-id"]],)).fetchall()
        self.assertEqual({event["action"] for event in events}, {"plan_route", "generate_plan"})
        self.assertTrue(all(event["actor_id"] == self.user["id"] and event["result"] == "success" for event in events))

    def test_chat_request_records_assistant_and_tool_usage(self):
        from backend.app.core.operation_audit import audit_context
        from backend.app.api import main

        async def process_message(*args, **kwargs):
            audit_context.get()["assistant_ids"] = ["primary_assistant", "book_hotel"]
            audit_context.get()["tool_calls"] = [{"name": "search_hotels", "agent_id": "book_hotel"}]
            return "已找到酒店。"

        main.app.dependency_overrides[main.get_session_data] = lambda: {"session_id": self.session_id}
        try:
            with patch.object(main, "process_user_message", process_message):
                response = self.request("POST", "/chat", json={"message": "查询酒店"})
        finally:
            main.app.dependency_overrides.clear()

        self.assertEqual(response.status_code, 200, response.text)
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchone()
        self.assertEqual(event["actor_id"], self.user["id"])
        self.assertEqual(event["action"], "chat")
        self.assertEqual(event["details"]["assistant_ids"], ["primary_assistant", "book_hotel"])
        self.assertEqual(event["details"]["tool_calls"][0]["name"], "search_hotels")

    def test_real_assistant_and_read_tool_execution_are_audited(self):
        import asyncio
        from langchain_core.messages import AIMessage
        from langchain_core.runnables import RunnableLambda
        from langchain_core.tools import tool
        from backend.app.admin.runtime import tool_node
        from backend.app.agents.assistants.assistant_base import Assistant
        from backend.app.api import main

        @tool
        def audit_lookup(query: str) -> str:
            """返回测试查询结果。"""
            return "查询成功"

        config = {"configurable": {"thread_id": self.session_id, "user_id": self.user["id"]},
                  "metadata": {"langgraph_node": "book_hotel_safe_tools"}}
        assistant = Assistant(RunnableLambda(lambda _: AIMessage(content="已完成")), "book_hotel")

        async def process_message(*args, **kwargs):
            await asyncio.to_thread(assistant, {"messages": []}, config)
            await asyncio.to_thread(tool_node([audit_lookup]).invoke, {"messages": [AIMessage(content="", tool_calls=[
                {"id": "audit-call", "name": "audit_lookup", "args": {"query": "PRIVATE-TEST-QUERY"}},
            ])]}, config)
            return "已完成"

        main.app.dependency_overrides[main.get_session_data] = lambda: {"session_id": self.session_id}
        try:
            with patch.object(main, "process_user_message", process_message), \
                    patch("backend.app.admin.runtime.assistant_runnable", side_effect=lambda _, original, state: original), \
                    patch("backend.app.admin.runtime.check_tool_enabled"), patch("backend.app.admin.runtime.mcp_tools", return_value=[]), \
                    patch("backend.app.admin.catalog.builtin_tools", return_value={}):
                response = self.request("POST", "/chat", json={"message": "查询酒店"})
        finally:
            main.app.dependency_overrides.clear()
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection(rows_as_dict=True) as conn:
            events = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchall()
        self.assertEqual({event["action"] for event in events}, {"chat", "invoke_assistant", "invoke_tool"})
        self.assertEqual(len(events), 3)
        self.assertTrue(all(event["actor_id"] == self.user["id"] and event["result"] == "success" for event in events))
        tool_event = next(event for event in events if event["action"] == "invoke_tool")
        self.assertEqual(tool_event["details"]["parameter_fields"], ["query"])
        self.assertNotIn("PRIVATE-TEST-QUERY", json.dumps(tool_event, ensure_ascii=False, default=str))
        chat_event = next(event for event in events if event["action"] == "chat")
        self.assertEqual(chat_event["details"]["assistant_ids"], ["book_hotel"])
        self.assertEqual(chat_event["details"]["tool_calls"][0]["name"], "audit_lookup")
        self.assertEqual(chat_event["details"]["tool_calls"][0]["parameter_fields"], ["query"])

    def test_stream_failure_records_actual_error_once_after_execution(self):
        from backend.app.api import main

        main.app.dependency_overrides[main.get_session_data] = lambda: {"session_id": self.session_id}
        try:
            with patch.object(main, "process_user_message", new=AsyncMock(side_effect=RuntimeError("模型服务连接超时"))):
                response = self.request("POST", "/chat/stream", json={"message": "查询酒店"})
        finally:
            main.app.dependency_overrides.clear()
        self.assertEqual(response.status_code, 200)
        self.assertIn('"type": "error"', response.text)
        self.assertNotIn('"type": "done"', response.text)
        with get_connection(rows_as_dict=True) as conn:
            events = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchall()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["result"], "failed")
        self.assertEqual(events[0]["details"]["error"], "模型服务连接超时")
        self.assertEqual(events[0]["details"]["error_type"], "RuntimeError")
        self.assertIn("RuntimeError", events[0]["details"]["traceback"])

    def test_route_failure_preserves_upstream_message_and_parameters(self):
        from backend.app.integrations.amap import AmapError

        with patch("backend.app.api.route_planning.plan_route", new=AsyncMock(side_effect=AmapError(502, "地图服务配额不足"))):
            response = self.request("POST", "/route-planning/routes", json={
                "origin_id": "origin", "destination_id": "destination", "mode": "walking",
            })
        self.assertEqual(response.status_code, 502)
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchone()
        self.assertEqual(event["result"], "failed")
        self.assertEqual(event["details"]["error"], "地图服务配额不足")
        self.assertEqual(event["details"]["parameters"]["mode"], "walking")

    def test_runtime_error_audit_keeps_error_content(self):
        add_operation_log(self.session_id, {"type": "error", "title": "业务执行失败", "content": "上游服务返回错误代码 E123"})
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE actor_id=%s AND action='runtime_error'",
                                 (self.user["id"],)).fetchone()
        self.assertEqual(event["details"]["error"], "上游服务返回错误代码 E123")

    def test_non_admin_user_operations_appear_in_admin_audit(self):
        other = create_user(f"audit-other-{self.suffix}", "test-password")
        client = TestClient(app)
        client.cookies.set("auth_token", create_auth_token(other["id"]))
        try:
            with patch("backend.app.api.route_planning.plan_route", new=AsyncMock(return_value={"routes": []})):
                response = client.post("/route-planning/routes", json={
                    "origin_id": "origin", "destination_id": "destination", "mode": "driving",
                })
            self.assertEqual(response.status_code, 200, response.text)
            rows = self.request("GET", "/admin/audit", params={"actor_id": other["id"]}).json()["items"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["actor_id"], other["id"])
            self.assertEqual(rows[0]["actor_name"], other["username"])
            self.assertEqual(rows[0]["action"], "plan_route")
        finally:
            client.close()
            with get_connection() as conn:
                conn.execute("DELETE FROM operation_log WHERE actor_id=%s", (other["id"],))
                conn.execute("DELETE FROM users WHERE id=%s", (other["id"],))

    @staticmethod
    def remove_session(session_id):
        with get_connection() as conn:
            conn.execute("DELETE FROM user_sessions WHERE session_id=%s", (session_id,))

    def test_naive_log_timestamp_is_interpreted_as_beijing_time(self):
        add_operation_log(self.session_id, {"type": "user_input", "title": "时间回归测试",
                                          "timestamp": "2026-12-07T16:13:00"})
        with get_connection() as conn:
            timestamp = conn.execute("SELECT created_time FROM operation_log WHERE session_id=%s",
                                     (self.session_id,)).fetchone()[0]
        self.assertEqual(timestamp.astimezone(timezone.utc), datetime(2026, 12, 7, 8, 13, tzinfo=timezone.utc))

    def test_failed_login_and_permission_denial_are_recorded(self):
        self.client.cookies.clear()
        response = self.request("POST", "/auth/login", json={"username": self.user["username"], "password": "wrong-password"})
        self.assertEqual(response.status_code, 401)
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchone()
            conn.execute("UPDATE users SET roles=2 WHERE id=%s", (self.user["id"],))
        self.assertEqual(event["result"], "failed")
        self.assertEqual(event["details"]["attempted_account"], self.user["username"])
        self.assertNotIn("wrong-password", json.dumps(event, default=str))
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        denied = self.request("POST", "/admin/settings", json={})
        self.assertEqual(denied.status_code, 403)
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (denied.headers["x-request-id"],)).fetchone()
        self.assertEqual(event["actor_id"], self.user["id"])
        self.assertEqual(event["result"], "failed")

    def test_failed_mcp_test_is_not_reported_as_success_due_to_http_200(self):
        resource_id = f"audit-mcp-{self.suffix}"
        self.resources.append(resource_id)
        response = self.request("POST", "/admin/mcp", json={"name": "审计测试 MCP", "url": "http://localhost:9999", "enabled": False})
        self.assertEqual(response.status_code, 200, response.text)
        resource_id = response.json()["item"]["id"]
        self.resources.append(resource_id)
        with patch("backend.app.admin.connections.mcp_rpc", new=AsyncMock(side_effect=ValueError("连接不可用"))):
            response = self.request("POST", f"/admin/mcp/{resource_id}/test")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["success"])
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchone()
        self.assertEqual(event["action"], "test_connection")
        self.assertEqual(event["result"], "failed")

    def test_audit_failure_does_not_turn_completed_operation_into_business_failure(self):
        with patch("backend.app.core.operation_audit.finish_audit", side_effect=RuntimeError("audit unavailable")), \
                self.assertLogs("backend.app.core.operation_audit", level="ERROR"):
            response = self.request("POST", "/auth/logout")
        self.assertEqual(response.status_code, 200)

    def test_profile_change_preserves_public_before_and_after(self):
        username = f"audit-renamed-{self.suffix}"
        response = self.request("PATCH", "/auth/profile", json={"username": username})
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection(rows_as_dict=True) as conn:
            rows = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["details"]["before_data"]["username"], self.user["username"])
        self.assertEqual(rows[0]["details"]["after_data"]["username"], username)
        self.assertNotIn("password", json.dumps(rows, default=str))

    def test_unexecuted_approval_is_not_marked_as_success(self):
        with patch("backend.app.api.main.approvals_enabled", return_value=False):
            response = self.request("POST", "/approve-action")
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection(rows_as_dict=True) as conn:
            event = conn.execute("SELECT * FROM operation_log WHERE request_id=%s", (response.headers["x-request-id"],)).fetchone()
        self.assertEqual(event["result"], "failed")
        self.assertIn("审批未执行", event["details"]["error"])

    def test_actor_snapshot_failure_does_not_block_logout(self):
        with patch("backend.app.core.auth_manager.get_user_from_token", side_effect=RuntimeError("lookup unavailable")), \
                self.assertLogs("backend.app.core.operation_audit", level="ERROR"):
            response = self.request("POST", "/auth/logout")
        self.assertEqual(response.status_code, 200)

    def test_audit_failure_after_profile_commit_does_not_report_business_failure(self):
        username = f"audit-committed-{self.suffix}"
        with patch("backend.app.core.operation_audit.finish_audit", side_effect=RuntimeError("audit unavailable")), \
                self.assertLogs("backend.app.core.operation_audit", level="ERROR"):
            response = self.request("PATCH", "/auth/profile", json={"username": username})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["username"], username)
