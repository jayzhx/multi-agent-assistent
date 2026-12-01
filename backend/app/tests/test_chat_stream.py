import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

# 导入时屏蔽外部向量库健康检查，流式测试不依赖该服务。
with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.api import main
    from backend.app.services import chat_service
from backend.app.core.state import State


class ChatStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_graph_streams_tokens_from_sync_model_invoke(self):
        model = FakeListChatModel(responses=["你好，欢迎出发"])
        builder = StateGraph(State)
        builder.add_node("primary_assistant", lambda state, config: {"messages": model.invoke(state["messages"], config)})
        builder.add_edge(START, "primary_assistant")
        builder.add_edge("primary_assistant", END)
        graph = builder.compile(checkpointer=MemorySaver())
        emitted = []

        async def emit(event):
            emitted.append(event)

        with patch.object(chat_service, "multi_agentic_graph", graph), patch.object(chat_service, "WEB_APP_AVAILABLE", False):
            response = await chat_service.process_user_message({"config": {"thread_id": "stream-test"}}, "你好", emit=emit)
        self.assertEqual(response, "你好，欢迎出发")
        deltas = [event["content"] for event in emitted if event["type"] == "delta"]
        self.assertGreater(len(deltas), 1)
        self.assertEqual("".join(deltas), response)
        self.assertEqual([event["status"] for event in emitted if event["type"] == "step"], ["running", "completed"])

    async def test_streams_only_assistant_text_and_actual_progress(self):
        old = AIMessage(content="旧回答", id="old")
        answer = AIMessage(content="你好", id="new")
        events = [
            {"event": "on_chain_start", "name": "guardrail_check", "run_id": "check", "metadata": {"langgraph_node": "guardrail_check"}},
            {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "guardrail_check"}, "data": {"chunk": AIMessageChunk(content='{"reasoning":"内部检查"}')}},
            {"event": "on_chain_end", "name": "guardrail_check", "run_id": "check", "metadata": {"langgraph_node": "guardrail_check"}},
            {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "primary_assistant"}, "data": {"chunk": AIMessageChunk(content="你", additional_kwargs={"reasoning_content": "内部推理"})}},
            {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "primary_assistant"}, "data": {"chunk": AIMessageChunk(content="好")}},
            {"event": "on_tool_start", "name": "search_flights", "run_id": "tool", "data": {"input": {"secret": "private"}}},
            {"event": "on_tool_end", "name": "search_flights", "run_id": "tool", "data": {"output": "private result"}},
            {"event": "on_chain_stream", "name": "LangGraph", "parent_ids": [], "data": {"chunk": {"messages": [old, HumanMessage(content="你好", id="user"), answer]}}},
        ]

        async def event_stream(*args, **kwargs):
            for event in events:
                yield event

        graph = SimpleNamespace(astream_events=event_stream, get_state=lambda _: SimpleNamespace(next=(), values={"messages": [old]}))
        emitted = []

        async def emit(event):
            emitted.append(event)

        with patch.object(chat_service, "multi_agentic_graph", graph), patch.object(chat_service, "WEB_APP_AVAILABLE", False):
            response = await chat_service.process_user_message({"session_id": "test", "config": {}}, "你好", emit=emit)
        self.assertEqual(response, "你好")
        self.assertEqual("".join(item["content"] for item in emitted if item["type"] == "delta"), "你好")
        self.assertEqual([item["status"] for item in emitted if item.get("id") == "tool"], ["running", "completed"])
        self.assertNotIn("private", json.dumps(emitted))
        self.assertNotIn("内部", json.dumps(emitted, ensure_ascii=False))

    async def test_stream_errors_are_not_reported_as_success(self):
        async def broken_stream(*args, **kwargs):
            raise RuntimeError("upstream failed")
            yield

        graph = SimpleNamespace(astream_events=broken_stream, get_state=lambda _: SimpleNamespace(values={"messages": []}))
        with patch.object(chat_service, "multi_agentic_graph", graph), patch.object(chat_service, "WEB_APP_AVAILABLE", False):
            with self.assertRaises(RuntimeError):
                await chat_service.process_user_message({"config": {}}, "你好", emit=AsyncMock())

    async def test_sensitive_action_pauses_without_executing_tool(self):
        pending = AIMessage(content="", id="pending", tool_calls=[{"id": "call-1", "name": "book_hotel", "args": {"hotel_id": 1}}])

        async def event_stream(*args, **kwargs):
            yield {"event": "on_chain_stream", "parent_ids": [], "data": {"chunk": {"messages": [pending]}}}

        graph = SimpleNamespace(astream_events=event_stream, get_state=Mock(side_effect=[
            SimpleNamespace(values={"messages": []}),
            SimpleNamespace(next=("book_hotel_sensitive_tools",), values={"messages": [pending]}),
        ]), update_state=Mock())
        emit = AsyncMock()
        with patch.object(chat_service, "multi_agentic_graph", graph), patch.object(chat_service, "WEB_APP_AVAILABLE", True), patch.object(chat_service, "add_operation_log"), patch.object(chat_service, "set_pending_action", return_value=1) as save, patch("backend.app.integrations.feishu.approval_service.create_approval_instance", new=AsyncMock(return_value=None)):
            response = await chat_service.process_user_message({"session_id": "test", "config": {}}, "预订酒店", emit=emit)
        self.assertIn("需要用户审批", response)
        save.assert_called_once()
        self.assertEqual(emit.await_args.args[0]["status"], "waiting")



class ChatStreamEndpointTests(unittest.TestCase):
    def test_save_failure_emits_error_without_done(self):
        main.app.dependency_overrides[main.get_session_data] = lambda: {"session_id": "test"}
        try:
            with patch.object(main, "process_user_message", new=AsyncMock(return_value="你好")), patch.object(main, "update_user_chat_history", side_effect=RuntimeError("storage unavailable")):
                response = TestClient(main.app).post("/chat/stream", json={"message": "查询航班"})
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            self.assertEqual([event["type"] for event in events], ["error"])
        finally:
            main.app.dependency_overrides.clear()

    def test_sse_finishes_after_history_is_saved(self):
        async def process(session, message, emit):
            await emit({"type": "step", "id": "step-1", "title": "查询航班", "status": "completed"})
            await emit({"type": "delta", "content": "你好"})
            return "你好"

        main.app.dependency_overrides[main.get_session_data] = lambda: {"session_id": "test"}
        try:
            with patch.object(main, "process_user_message", process), patch.object(main, "update_user_chat_history") as save:
                response = TestClient(main.app).post("/chat/stream", json={"message": "查询航班"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/event-stream", response.headers["content-type"])
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            self.assertEqual([event["type"] for event in events], ["step", "delta", "done"])
            self.assertEqual(events[-1]["response"], "你好")
            self.assertEqual(save.call_args.kwargs["steps"][0]["id"], "step-1")
        finally:
            main.app.dependency_overrides.clear()
