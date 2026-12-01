import unittest
import uuid
import json
import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.app.api.main import app
from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.suffix = uuid.uuid4().hex[:10]
        self.user = create_user(f"admin-test-{self.suffix}", "test-password")
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        self.resource_ids = []
        self.order_ids = []
        self.extra_user_ids = []

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM admin_resources WHERE id = ANY(%s)", (self.resource_ids,))
            conn.execute("DELETE FROM admin_audit WHERE actor_id = %s", (self.user["id"],))
            conn.execute("DELETE FROM orders WHERE id = ANY(%s)", (self.order_ids,))
            conn.execute("DELETE FROM user_sessions WHERE user_id = ANY(%s)", (self.extra_user_ids,))
            conn.execute("DELETE FROM users WHERE id = ANY(%s)", (self.extra_user_ids,))
            conn.execute("DELETE FROM user_sessions WHERE user_id = %s", (self.user["id"],))
            conn.execute("DELETE FROM users WHERE id = %s", (self.user["id"],))

    def promote(self):
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles = ARRAY['admin'] WHERE id = %s", (self.user["id"],))

    def test_admin_requires_login_and_role(self):
        self.assertEqual(TestClient(app).get("/admin/me").status_code, 401)
        self.assertEqual(self.client.get("/admin/me").status_code, 403)
        self.promote()
        self.assertEqual(self.client.get("/admin/me").status_code, 200)

    def test_settings_are_persistent_redacted_and_audited(self):
        self.promote()
        response = self.client.post("/admin/settings", json={
            "id": f"integration-{self.suffix}", "kind": "integration", "name": "测试集成",
            "config": {"password": "nested-secret"}, "secret": "test-secret", "enabled": False,
        })
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["item"]
        self.resource_ids.append(item["id"])
        self.assertNotIn("test-secret", response.text)
        self.assertNotIn("nested-secret", response.text)
        self.assertTrue(item["secret_configured"])
        updated = self.client.put(f"/admin/settings/{item['id']}", json={"name": "更新集成"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertTrue(updated.json()["item"]["secret_configured"])
        rows = self.client.get("/admin/audit", params={"target_type": "settings"}).json()["items"]
        self.assertTrue(any(row["target_id"] == item["id"] for row in rows))

    def test_document_upload_search_retry_and_delete(self):
        self.promote()
        response = self.client.post("/admin/knowledge", json={"name": "测试知识库", "description": self.suffix})
        self.assertEqual(response.status_code, 200, response.text)
        knowledge_id = response.json()["item"]["id"]
        self.resource_ids.append(knowledge_id)
        uploaded = self.client.post(f"/admin/knowledge/{knowledge_id}/documents?filename=policy.md",
                                    content="# 退款规则\n出发前三天可以申请全额退款。".encode(),
                                    headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        document_id = uploaded.json()["item"]["id"]
        result = self.client.post(f"/admin/knowledge/{knowledge_id}/search", json={"query": "退款", "top_k": 5})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("全额退款", result.json()["items"][0]["content"])
        self.assertEqual(self.client.post(f"/admin/documents/{document_id}/retry").status_code, 200)
        self.assertEqual(self.client.delete(f"/admin/documents/{document_id}").status_code, 200)
        self.assertEqual(self.client.post(f"/admin/knowledge/{knowledge_id}/search", json={"query": "退款"}).json()["items"], [])

    def test_admin_cannot_disable_or_demote_self(self):
        self.promote()
        path = f"/admin/users/{self.user['id']}"
        self.assertEqual(self.client.put(path, json={"status": "disabled"}).status_code, 400)
        self.assertEqual(self.client.put(path, json={"roles": ["user"]}).status_code, 400)

    def test_invalid_bindings_and_settings_are_rejected(self):
        self.promote()
        response = self.client.post("/admin/knowledge", json={"name": "无效绑定", "agent_ids": ["missing-agent"]})
        self.assertEqual(response.status_code, 400, response.text)
        response = self.client.post("/admin/mcp", json={"name": "无效服务", "url": "file:///test", "transport": "streamable_http"})
        self.assertEqual(response.status_code, 422, response.text)

    def test_redaction_preserves_tool_parameter_definitions(self):
        from backend.app.admin.storage import save_resource
        self.promote()
        tool_id = "schema-test-" + self.suffix
        self.resource_ids.append(tool_id)
        schema = {"type": "object", "properties": {"api_key": {"type": "string"}, "max_tokens": {"type": "integer"}}}
        save_resource("tools", {"name": "参数结构测试", "source": "builtin", "input_schema": schema, "enabled": False}, resource_id=tool_id, seed=True)
        response = self.client.get(f"/admin/tools/{tool_id}")
        self.assertEqual(response.json()["item"]["input_schema"], schema)

    def test_mutating_tool_test_requires_approval(self):
        self.promote()
        response = self.client.post("/admin/tools/book_hotel/test", json={"arguments": {"hotel_id": 1}})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["approval_required"])
        self.assertFalse(response.json()["executed"])

    def test_mcp_business_error_is_not_reported_as_success(self):
        from backend.app.admin.connections import rpc_result
        with self.assertRaises(ValueError):
            rpc_result({"jsonrpc": "2.0", "id": "test", "result": {"isError": True, "content": [{"type": "text", "text": "failed"}]}})

    def test_queued_approval_rechecks_agent_binding(self):
        from backend.app.admin.storage import save_resource
        from backend.app.db.user_data_manager import set_pending_action, sync_session_identity
        from backend.app.services.chat_service import process_user_decision
        agent_id = "agent-test-" + self.suffix
        self.resource_ids.append(agent_id)
        save_resource("agents", {"name": "绑定校验测试", "enabled": True, "tool_ids": []}, resource_id=agent_id, seed=True)
        session_id = f"test-admin-approval-{self.user['id']}"
        config = {"user_id": self.user["id"], "passenger_id": self.user["passenger_id"], "thread_id": session_id}
        sync_session_identity(session_id, self.user, config)
        set_pending_action(session_id, {"agent_id": agent_id, "tool_calls": [{"id": "test-call", "name": "fetch_user_orders", "args": {}}]})
        result = asyncio.run(process_user_decision({"session_id": session_id, "config": config}, "approve"))
        self.assertIn("工具绑定已变更", result)
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s", (session_id,)).fetchone()[0]
        self.assertEqual(status, "failed")

    def test_disabled_account_cannot_reuse_cookie_or_login(self):
        self.promote()
        with get_connection() as conn:
            conn.execute("UPDATE users SET status='disabled' WHERE id=%s", (self.user["id"],))
        self.assertEqual(self.client.get("/admin/me").status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json={"username": self.user["username"], "password": "test-password"}).status_code, 401)

    def test_order_queries_and_details_use_actual_owners(self):
        self.promote()
        response = self.client.get("/admin/orders", params={"page_size": 1})
        self.assertEqual(response.status_code, 200, response.text)
        for item in response.json()["items"]:
            detail = self.client.get(f"/admin/orders/{item['id']}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["item"]["user"]["id"], item["user_id"])

    def create_test_order(self):
        owner = create_user(f"admin-order-owner-{self.suffix}", "test-password")
        self.extra_user_ids.append(owner["id"])
        with get_connection() as conn:
            supplier_id = conn.execute("SELECT id FROM suppliers ORDER BY id LIMIT 1").fetchone()[0]
            order_id = conn.execute("""INSERT INTO orders(order_no,user_id,supplier_id,order_type,status,idempotency_key)
                VALUES (%s,%s,%s,'hotel','confirmed',%s) RETURNING id""",
                (f"ADMIN-TEST-{self.suffix}", owner["id"], supplier_id, self.suffix)).fetchone()[0]
        self.order_ids.append(order_id)
        return order_id, owner

    def test_admin_order_request_preserves_owner_and_rejects_duplicate(self):
        self.promote()
        order_id, owner = self.create_test_order()
        with patch("backend.app.api.main.create_approval_instance", new=AsyncMock(return_value=None)):
            response = self.client.post(f"/admin/orders/{order_id}/cancel-request")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.client.post(f"/admin/orders/{order_id}/cancel-request").status_code, 409)
        with get_connection(rows_as_dict=True) as conn:
            row = conn.execute("""SELECT s.user_id,p.action FROM pending_actions p JOIN user_sessions s USING(session_id)
                WHERE p.session_id=%s""", (f"admin-order-{order_id}",)).fetchone()
        self.assertEqual(row["user_id"], owner["id"])
        self.assertEqual(row["action"]["tool_calls"][0]["args"]["order_id"], order_id)
        self.assertEqual(row["action"]["tool_calls"][0]["name"], "cancel_hotel")

    def test_admin_order_update_rejects_invalid_dates(self):
        self.promote()
        order_id, _ = self.create_test_order()
        response = self.client.post(f"/admin/orders/{order_id}/update-request", json={"start_date": "2026-12-04", "end_date": "2026-12-03"})
        self.assertEqual(response.status_code, 422, response.text)

    def test_configuration_secrets_are_encrypted_and_masks_preserve_values(self):
        self.promote()
        response = self.client.post("/admin/settings", json={"kind": "integration", "name": "加密测试",
                                   "config": {"password": "encrypted-value"}, "secret": "top-secret"})
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["item"]
        self.resource_ids.append(item["id"])
        with get_connection() as conn:
            row = conn.execute("SELECT data,credentials FROM admin_resources WHERE id=%s", (item["id"],)).fetchone()
        self.assertNotIn("encrypted-value", json.dumps(row))
        self.assertNotIn("top-secret", json.dumps(row))
        self.client.put(f"/admin/settings/{item['id']}", json={"config": item["config"]})
        from backend.app.admin.storage import get_resource
        self.assertEqual(get_resource("settings", item["id"], private=True)["config"]["password"], "encrypted-value")

    def test_agent_configuration_builds_runtime_model_and_bound_knowledge(self):
        from backend.app.admin.runtime import assistant_runnable
        from backend.app.admin.storage import get_resource, save_resource
        from backend.app.agents.assistants.primary_assistant import primary_assistant_runnable
        from langchain_core.messages import HumanMessage
        self.promote()
        knowledge_id = self.client.post("/admin/knowledge", json={"name": "运行时知识测试"}).json()["item"]["id"]
        self.resource_ids.append(knowledge_id)
        self.client.post(f"/admin/knowledge/{knowledge_id}/documents?filename=runtime.txt", content="运行时知识校验码 RUNTIME-BOUND-2026".encode())
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        try:
            updated = self.client.put("/admin/agents/agent-primary_assistant", json={"knowledge_base_ids": [knowledge_id]})
            self.assertEqual(updated.status_code, 200, updated.text)
            runtime = assistant_runnable("primary_assistant", primary_assistant_runnable,
                                         {"messages": [HumanMessage(content="运行时知识校验码")], "user_info": ""})
            prompt = runtime.first.invoke({"messages": [HumanMessage(content="测试")], "user_info": ""})
            self.assertIn("RUNTIME-BOUND-2026", str(prompt))
            self.assertTrue(runtime.last.kwargs.get("tools"))
        finally:
            save_resource("agents", agent, self.user["id"], resource_id=agent["id"], seed=False)
            from backend.app.admin.routes import sync_bindings
            sync_bindings("agents", agent["id"], agent)

    def test_integration_allows_empty_optional_url(self):
        self.promote()
        response = self.client.post("/admin/settings", json={"kind": "integration", "name": "可选地址", "url": "", "config": {}})
        self.assertEqual(response.status_code, 200, response.text)
        self.resource_ids.append(response.json()["item"]["id"])

    def test_mcp_sync_and_runtime_tool_use_real_http_protocol(self):
        self.promote()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if "id" not in payload:
                    self.send_response(202)
                    self.end_headers()
                    return
                method = payload["method"]
                result = {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "test", "version": "1"}}
                if method == "tools/list":
                    result = {"tools": [{"name": "echo", "description": "回显测试", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}]}
                if method == "tools/call":
                    result = {"content": [{"type": "text", "text": payload["params"]["arguments"]["text"]}]}
                body = json.dumps({"jsonrpc": "2.0", "id": payload["id"], "result": result}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            response = self.client.post("/admin/mcp", json={"name": "MCP 联调", "url": f"http://127.0.0.1:{server.server_port}/mcp", "enabled": True})
            self.assertEqual(response.status_code, 200, response.text)
            connection_id = response.json()["item"]["id"]
            self.resource_ids.append(connection_id)
            synced = self.client.post(f"/admin/mcp/{connection_id}/sync")
            self.assertTrue(synced.json()["success"], synced.text)
            tools = self.client.get("/admin/tools?source=mcp&page_size=100").json()["items"]
            tool_id = next(item["id"] for item in tools if item.get("mcp_id") == connection_id and item["name"] == "echo")
            self.resource_ids.append(tool_id)
            from backend.app.admin.runtime import mcp_tools
            tool = next(tool for tool in mcp_tools() if tool.name == tool_id)
            self.assertEqual(tool.invoke({"text": "联调成功"})["content"][0]["text"], "联调成功")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
