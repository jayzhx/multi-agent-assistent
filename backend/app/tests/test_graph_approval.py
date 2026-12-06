import unittest
import uuid
import subprocess
import sys
import asyncio
import json
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.services import chat_service
    from backend.app.api.main import approve_action, reject_action
from backend.app.admin.runtime import tool_node
from backend.app.admin.catalog import seed_catalog
from backend.app.core.auth_manager import create_user
from backend.app.core.state import State
from backend.app.db.database import get_connection
from backend.app.db.checkpoints import PostgresCheckpointer, close_checkpointers
from backend.app.db.user_data_manager import attach_external_approval, get_pending_action, sync_session_identity
from backend.app.db.user_data_manager import claim_pending_action


class GraphApprovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        seed_catalog()
        self.user = create_user("graph-approval-" + uuid.uuid4().hex[:10], "test-password")
        session_id = "graph-approval-" + uuid.uuid4().hex
        self.session = {"session_id": session_id, "config": {
            "thread_id": session_id, "user_id": self.user["id"], "passenger_id": self.user["passenger_id"]}}
        sync_session_identity(session_id, self.user, self.session["config"])
        self.executed = []
        self.model_inputs = []
        self.fail_tool = False
        self.fail_model = False
        self.second_action = False
        self.call_count = 1
        self.request_keys = []
        self.hotel_id = None
        self.hotel_dates = {}

        @tool
        async def book_hotel(hotel_id: int, config: RunnableConfig) -> str:
            """测试酒店预订。"""
            self.executed.append(hotel_id)
            self.request_keys.append(config["configurable"]["order_request_id"])
            if self.fail_tool:
                raise ValueError("库存不足")
            return f"真实预订结果：酒店 {hotel_id}，订单 TEST-{hotel_id}"

        def assistant(state):
            self.model_inputs.append(list(state["messages"]))
            results = [msg for msg in state["messages"] if isinstance(msg, ToolMessage)]
            if results:
                if self.fail_model:
                    raise RuntimeError("模型暂时不可用")
                if not self.second_action or len(results) > 1:
                    return {"messages": AIMessage(content="模型已读取：" + results[-1].content)}
            number = len(results) + 1
            return {"messages": AIMessage(content="", tool_calls=[
                {"id": f"call-{number + offset}", "name": "book_hotel", "args": {"hotel_id": self.hotel_id or number + offset, **self.hotel_dates}}
                for offset in range(self.call_count)])}

        self.tool_registry = {"book_hotel": book_hotel}
        self.enterContext(patch("backend.app.admin.catalog.builtin_tools", return_value=self.tool_registry))
        self.enterContext(patch("backend.app.admin.runtime.mcp_tools", return_value=[]))
        self.enterContext(patch("backend.app.integrations.feishu.approval_service.create_approval_instance",
                                new=AsyncMock(return_value=None)))
        self.feishu_instance = self.enterContext(patch(
            "backend.app.integrations.feishu.event_service.get_approval_instance",
            new=AsyncMock(return_value={"status": "APPROVED", "timeline": [
                {"type": "PASS", "user_id": "human-approver", "task_id": "approval-task"},
            ]}),
        ))
        builder = StateGraph(State)
        builder.add_node("book_hotel", assistant)
        builder.add_node("book_hotel_sensitive_tools", tool_node([book_hotel]))
        builder.add_edge(START, "book_hotel")
        builder.add_conditional_edges("book_hotel", lambda state: "book_hotel_sensitive_tools"
                                     if state["messages"][-1].tool_calls else END)
        builder.add_edge("book_hotel_sensitive_tools", "book_hotel")
        self.builder = builder
        self.graph = builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=["book_hotel_sensitive_tools"])
        self.enterContext(patch.object(chat_service, "multi_agentic_graph", self.graph))

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (self.user["id"],))
            conn.execute("DELETE FROM users WHERE id=%s", (self.user["id"],))

    def snapshot(self):
        return self.graph.get_state({"configurable": self.session["config"]})

    async def pause(self):
        return await chat_service.process_user_message(self.session, "预订酒店")

    async def test_wait_does_not_add_fake_result_or_run_model_again(self):
        await self.pause()
        self.assertEqual(self.executed, [])
        self.assertFalse(any(isinstance(msg, ToolMessage) for msg in self.snapshot().values["messages"]))
        original = get_pending_action(self.session["session_id"])
        with patch("backend.app.services.readonly_chat.process_readonly_query",
                   new=AsyncMock(return_value="当前业务仍在等待审批，尚未执行。")):
            reply = await chat_service.process_user_message(self.session, "订好了吗？")
        self.assertIn("审批", reply)
        self.assertEqual(len(self.model_inputs), 1)
        self.assertEqual(original, get_pending_action(self.session["session_id"]))

    async def test_approve_resumes_tool_then_model_and_duplicate_does_not_execute(self):
        await self.pause()
        reply = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("模型已读取：真实预订结果", reply)
        self.assertEqual(self.executed, [1])
        self.assertEqual(self.snapshot().next, ())
        self.assertEqual(len([msg for msg in self.model_inputs[-1] if isinstance(msg, ToolMessage)]), 1)
        await chat_service.process_user_decision(self.session, "approve")
        self.assertEqual(self.executed, [1])

    async def test_reject_skips_tool_and_returns_rejection_to_model(self):
        await self.pause()
        reply = await chat_service.process_user_decision(self.session, "reject")
        self.assertEqual(self.executed, [])
        self.assertIn("模型已读取", reply)
        self.assertIn("拒绝", reply)
        self.assertEqual(self.snapshot().next, ())

    async def test_web_approval_returns_saved_results_without_waiting_for_model(self):
        await self.pause()

        response = await approve_action(None, self.session)
        payload = json.loads(response.body)

        self.assertIn("真实预订结果：酒店 1，订单 TEST-1", payload["response"])
        self.assertNotIn("模型已读取", payload["response"])
        self.assertEqual(self.executed, [1])
        self.assertEqual(len(self.model_inputs), 1)
        self.assertIsNone(payload["pending_action"])
        self.assertIsNone(get_pending_action(self.session["session_id"]))
        # 后续聊天从已保存的工具结果继续，不能再次执行已批准的预订。
        reply = await chat_service.process_user_message(self.session, "刚才的结果是什么？")
        self.assertIn("TEST-1", reply)
        self.assertEqual(self.executed, [1])

    async def test_web_approval_returns_all_tool_results(self):
        self.call_count = 2
        await self.pause()

        response = await approve_action(None, self.session)
        payload = json.loads(response.body)

        self.assertIn("TEST-1", payload["response"])
        self.assertIn("TEST-2", payload["response"])
        self.assertEqual(self.executed, [1, 2])
        self.assertEqual(len(self.model_inputs), 1)

    async def test_web_approval_returns_execution_failure_without_success_message(self):
        self.fail_tool = True
        await self.pause()

        response = await approve_action(None, self.session)
        payload = json.loads(response.body)

        self.assertIn("库存不足", payload["response"])
        self.assertNotIn("成功", payload["response"])
        self.assertEqual(len(self.model_inputs), 1)
        self.assertIsNone(payload["pending_action"])
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s",
                                 (self.session["session_id"],)).fetchone()[0]
        self.assertEqual(status, "failed")

    async def test_web_rejection_returns_without_running_tool_or_model(self):
        await self.pause()

        response = await reject_action(None, self.session)
        payload = json.loads(response.body)

        self.assertIn("拒绝", payload["response"])
        self.assertEqual(self.executed, [])
        self.assertEqual(len(self.model_inputs), 1)
        self.assertIsNone(payload["pending_action"])

    async def test_failure_is_returned_to_model_and_marks_action_failed(self):
        self.fail_tool = True
        await self.pause()
        reply = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("库存不足", reply)
        self.assertNotIn("成功", reply)
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s",
                                  (self.session["session_id"],)).fetchone()[0]
        self.assertEqual(status, "failed")

    async def test_new_sensitive_call_requires_new_approval(self):
        self.second_action = True
        await self.pause()
        first = get_pending_action(self.session["session_id"])
        reply = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("审批", reply)
        self.assertEqual(self.executed, [1])
        second = get_pending_action(self.session["session_id"])
        self.assertNotEqual(first["request_id"], second["request_id"])
        await chat_service.process_user_decision(self.session, "approve")
        self.assertEqual(self.executed, [1, 2])

    async def test_model_failure_keeps_real_result_and_approved_status(self):
        await self.pause()
        self.fail_model = True
        reply = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("真实预订结果", reply)
        self.assertEqual(self.executed, [1])
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s",
                                  (self.session["session_id"],)).fetchone()[0]
        self.assertEqual(status, "approved")
        self.fail_model = False
        reply = await chat_service.process_user_message(self.session, "刚才的结果是什么？")
        self.assertIn("TEST-1", reply)
        self.assertEqual(self.executed, [1])

    async def test_old_feishu_event_cannot_approve_new_action(self):
        from backend.app.integrations.feishu.event_service import apply_feishu_status
        self.second_action = True
        await self.pause()
        with get_connection() as conn:
            action_id = conn.execute("SELECT id FROM pending_actions WHERE session_id=%s",
                                     (self.session["session_id"],)).fetchone()[0]
        instance = "instance-" + uuid.uuid4().hex
        attach_external_approval(action_id, provider="feishu", instance_code=instance)
        await apply_feishu_status(instance, "APPROVED")
        self.assertEqual(self.executed, [1])
        await apply_feishu_status(instance, "APPROVED")
        self.assertEqual(self.executed, [1])
        self.assertIsNotNone(get_pending_action(self.session["session_id"]))

    async def test_feishu_auto_pass_keeps_action_pending_until_web_approval(self):
        from backend.app.integrations.feishu.event_service import apply_feishu_status
        await self.pause()
        with get_connection() as conn:
            action_id = conn.execute("SELECT id FROM pending_actions WHERE session_id=%s",
                                     (self.session["session_id"],)).fetchone()[0]
        instance = "auto-pass-" + uuid.uuid4().hex
        attach_external_approval(action_id, provider="feishu", instance_code=instance)
        original = get_pending_action(self.session["session_id"])
        self.feishu_instance.return_value = {"status": "APPROVED", "timeline": [
            {"type": "START", "user_id": "applicant"},
            {"type": "AUTO_PASS", "open_id": "", "task_id": "auto-task"},
        ]}

        reply = await apply_feishu_status(instance, "APPROVED")
        await apply_feishu_status(instance, "APPROVED")

        self.assertIn("人工", reply)
        self.assertEqual(self.executed, [])
        self.assertEqual(get_pending_action(self.session["session_id"]), original)
        with get_connection() as conn:
            state = conn.execute("SELECT status,decision,external_status FROM pending_actions WHERE id=%s",
                                 (action_id,)).fetchone()
        self.assertEqual(state, ("pending", None, "AUTO_APPROVED"))
        await chat_service.process_user_decision(self.session, "approve")
        self.assertEqual(self.executed, [1])

    async def test_session_lock_blocks_concurrent_approval_without_claiming(self):
        from backend.app.db.session_lock import session_lock
        await self.pause()
        async with session_lock(self.session["session_id"]):
            response = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("其他请求", response)
        self.assertEqual(self.executed, [])
        self.assertIsNotNone(get_pending_action(self.session["session_id"]))

    async def test_restart_keeps_approval_and_another_process_can_read_checkpoint(self):
        from backend.app.core.settings import get_settings
        await self.pause()
        action = get_pending_action(self.session["session_id"])
        close_checkpointers()
        source = """
import json
import os
import sys
from backend.app.core.settings import Config
from backend.app.db.checkpoints import PostgresCheckpointer
Config.DATABASE_NAME = sys.argv[1]
for name, value in json.loads(os.environ['TEST_DATABASE_CONNECTION']).items():
    setattr(Config, name, value)
row = PostgresCheckpointer().get_tuple({'configurable': {'thread_id': sys.argv[2]}})
assert row.checkpoint['channel_values']['messages'][-1].tool_calls[0]['name'] == 'book_hotel'
print('checkpoint-restored')
"""
        settings = get_settings()
        # 子进程复用本次测试连接，避免隔离运行时误连环境中的业务数据库。
        connection = {name: getattr(settings, name) for name in
                      ("DATABASE_HOST", "DATABASE_PORT", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_SCHEMA")}
        child = subprocess.run([sys.executable, "-c", source, settings.DATABASE_NAME, self.session["session_id"]],
                               env={**os.environ, "TEST_DATABASE_CONNECTION": json.dumps(connection)},
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertIn("checkpoint-restored", child.stdout)
        self.graph = self.builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=["book_hotel_sensitive_tools"])
        chat_service.multi_agentic_graph = self.graph
        self.assertEqual(action, get_pending_action(self.session["session_id"]))
        reply = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("模型已读取：真实预订结果", reply)
        self.assertEqual(self.executed, [1])

    async def test_multiple_calls_receive_results_and_distinct_request_keys(self):
        self.call_count = 2
        await self.pause()
        await chat_service.process_user_decision(self.session, "approve")
        self.assertEqual(self.executed, [1, 2])
        self.assertEqual(len(set(self.request_keys)), 2)
        results = [message for message in self.model_inputs[-1] if isinstance(message, ToolMessage)]
        self.assertEqual([message.tool_call_id for message in results], ["call-1", "call-2"])
        self.assertTrue(all("真实预订结果" in message.content for message in results))

    async def test_order_page_cannot_replace_graph_approval_while_processing(self):
        from fastapi import HTTPException
        from backend.app.api.main import create_pending_approval
        from backend.app.db.session_lock import session_lock
        await self.pause()
        original = get_pending_action(self.session["session_id"])
        async with session_lock(self.session["session_id"]):
            with self.assertRaises(HTTPException) as error:
                await create_pending_approval(self.session["session_id"], {"tool_calls": []})
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(original, get_pending_action(self.session["session_id"]))

    async def test_unsettled_processing_without_results_does_not_create_new_approval(self):
        await self.pause()
        action = claim_pending_action(self.session["session_id"])
        response = await chat_service.process_user_message(self.session, "继续处理")
        self.assertIn("核对", response)
        self.assertIsNone(get_pending_action(self.session["session_id"]))
        with get_connection() as conn:
            rows = conn.execute("SELECT status,action->>'request_id' FROM pending_actions WHERE session_id=%s",
                                (self.session["session_id"],)).fetchall()
        self.assertEqual(rows, [("processing", action["request_id"])])

    async def test_saved_tool_results_settle_processing_action_after_restart(self):
        await self.pause()
        action = claim_pending_action(self.session["session_id"])
        config = {"configurable": {**self.session["config"], "approval_request_id": action["request_id"]}}
        await asyncio.to_thread(self.graph.invoke, None, config, interrupt_after=[action["graph_node"]])
        close_checkpointers()
        await chat_service.process_user_message(self.session, "刚才的结果是什么？")
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s",
                                  (self.session["session_id"],)).fetchone()[0]
        self.assertEqual(status, "approved")
        self.assertEqual(self.executed, [1])

    async def test_feishu_approval_waits_for_brief_session_lock(self):
        from backend.app.integrations.feishu.event_service import apply_feishu_status
        from backend.app.db.session_lock import session_lock
        await self.pause()
        with get_connection() as conn:
            action_id = conn.execute("SELECT id FROM pending_actions WHERE session_id=%s",
                                     (self.session["session_id"],)).fetchone()[0]
        instance = "busy-" + uuid.uuid4().hex
        attach_external_approval(action_id, provider="feishu", instance_code=instance)
        async with session_lock(self.session["session_id"]):
            task = asyncio.create_task(apply_feishu_status(instance, "APPROVED"))
            await asyncio.sleep(0.2)
        await task
        self.assertEqual(self.executed, [1])

    async def test_saved_feishu_terminal_event_is_replayed_after_worker_start(self):
        from contextlib import suppress
        from backend.app.integrations.feishu.event_service import replay_pending_events
        from backend.app.db.user_data_manager import get_user_session
        await self.pause()
        with get_connection() as conn:
            action_id = conn.execute("SELECT id FROM pending_actions WHERE session_id=%s",
                                     (self.session["session_id"],)).fetchone()[0]
        attach_external_approval(action_id, provider="feishu", instance_code="replay-" + uuid.uuid4().hex,
                                 external_status="APPROVED")
        worker = asyncio.create_task(replay_pending_events())
        try:
            async def wait_for_reply():
                while True:
                    session = await asyncio.to_thread(get_user_session, self.session["session_id"])
                    if session["chat_history"]:
                        return session["chat_history"][-1]["ai_response"]
                    await asyncio.sleep(0.05)
            reply = await asyncio.wait_for(wait_for_reply(), timeout=20)
            self.assertIn("模型已读取：真实预订结果", reply)
            self.assertEqual(self.executed, [1])
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker

    async def test_uncertain_execution_keeps_processing_until_saved_result_is_recovered(self):
        await self.pause()
        original_invoke = self.graph.invoke

        def invoke_then_fail(*args, **kwargs):
            original_invoke(*args, **kwargs)
            raise RuntimeError("连接在工具结果保存后断开")

        with patch.object(self.graph, "invoke", side_effect=invoke_then_fail):
            response = await chat_service.process_user_decision(self.session, "approve")
        self.assertIn("核对", response)
        self.assertEqual(self.executed, [1])
        await chat_service.process_user_message(self.session, "查询刚才结果")
        self.assertEqual(self.executed, [1])
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM pending_actions WHERE session_id=%s",
                                  (self.session["session_id"],)).fetchone()[0]
        self.assertEqual(status, "approved")

    async def test_real_hotel_order_is_created_by_resumed_toolnode(self):
        from backend.app.agents.tools.hotels import book_hotel
        from backend.app.services.order_service import get_order_detail, list_user_orders

        with get_connection() as conn:
            product_id = conn.execute("""INSERT INTO products(product_code,product_type,name,price)
                VALUES (%s,'hotel','图恢复测试酒店',399) RETURNING id""",
                ("GRAPH-" + uuid.uuid4().hex.upper(),)).fetchone()[0]
            conn.execute("INSERT INTO hotel_products(product_id,location,room_type) VALUES (%s,'上海','标准间')", (product_id,))
        try:
            self.hotel_id = product_id
            self.hotel_dates = {"checkin_date": "2026-12-12", "checkout_date": "2026-12-14"}
            await self.pause()
            self.tool_registry["book_hotel"] = book_hotel
            response = await chat_service.process_user_decision(self.session, "approve")
            await chat_service.process_user_decision(self.session, "approve")
            orders = list_user_orders(self.user["id"])
            self.assertEqual(len(orders), 1, response)
            self.assertEqual(orders[0]["order_type"], "hotel")
            detail = get_order_detail(self.user["id"], orders[0]["id"])["detail"]
            self.assertEqual(detail["checkin_date"], "2026-12-12")
            self.assertEqual(detail["checkout_date"], "2026-12-14")
            self.assertEqual(orders[0]["total_amount"], 798)
            self.assertIn("模型已读取", response)
            self.assertIn(orders[0]["order_no"], response)
        finally:
            with get_connection() as conn:
                conn.execute("DELETE FROM orders WHERE user_id=%s", (self.user["id"],))
                conn.execute("DELETE FROM products WHERE id=%s", (product_id,))

    async def test_editing_pending_hotel_dates_updates_checkpoint_before_approval(self):
        from backend.app.agents.tools.hotels import book_hotel as real_book_hotel
        from backend.app.api import main as web_main
        from backend.app.schemas.api import ApprovalBookingDatesPayload
        from backend.app.services.order_service import get_order_detail, list_user_orders

        with get_connection() as conn:
            product_id = conn.execute("""INSERT INTO products(product_code,product_type,name,price)
                VALUES (%s,'hotel','审批日期编辑酒店',399) RETURNING id""",
                ("GRAPH-EDIT-" + uuid.uuid4().hex.upper(),)).fetchone()[0]
            conn.execute("INSERT INTO hotel_products(product_id,location,room_type) VALUES (%s,'上海','标准间')", (product_id,))
        try:
            self.hotel_id = product_id
            self.hotel_dates = {"checkin_date": "2026-12-12", "checkout_date": "2026-12-13"}
            await self.pause()
            original = get_pending_action(self.session["session_id"])
            before = self.snapshot()
            with patch.object(web_main, "approvals_enabled", return_value=True), \
                 patch("backend.app.agents.graph.multi_agentic_graph", self.graph):
                from fastapi import HTTPException
                from backend.app.db.user_data_manager import get_pending_action_record
                record = get_pending_action_record(self.session["session_id"])
                attach_external_approval(record["id"], provider="feishu", instance_code="edit-old-instance", external_status="PENDING")
                with patch.object(web_main, "cancel_approval_instance", new=AsyncMock(
                    side_effect=web_main.FeishuApprovalError("撤销失败"),
                )), self.assertRaises(HTTPException) as failure:
                    await web_main.update_pending_booking_dates(
                        ApprovalBookingDatesPayload(start_date="2026-12-12", end_date="2026-12-14"), self.session,
                    )
                self.assertEqual(failure.exception.status_code, 502)
                self.assertEqual(self.snapshot().config, before.config)
                self.assertEqual(get_pending_action(self.session["session_id"]), original)
                with patch.object(web_main, "cancel_approval_instance", new=AsyncMock()):
                    response = await web_main.update_pending_booking_dates(
                        ApprovalBookingDatesPayload(start_date="2026-12-12", end_date="2026-12-14"),
                        self.session,
                    )
            self.assertEqual(response.status_code, 200)
            self.tool_registry["book_hotel"] = real_book_hotel
            result = await chat_service.process_user_decision(self.session, "approve")
            orders = list_user_orders(self.user["id"])

            self.assertEqual(len(orders), 1, result)
            detail = get_order_detail(self.user["id"], orders[0]["id"])["detail"]
            self.assertEqual(detail["checkin_date"], "2026-12-12")
            self.assertEqual(detail["checkout_date"], "2026-12-14")
            self.assertEqual(orders[0]["total_amount"], 798)
        finally:
            with get_connection() as conn:
                conn.execute("DELETE FROM orders WHERE user_id=%s", (self.user["id"],))
                conn.execute("DELETE FROM products WHERE id=%s", (product_id,))
