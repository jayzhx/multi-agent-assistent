import json
import unittest
import uuid
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.agents.tools import lookup
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import assistant_runnable, tool_node
from backend.app.admin.storage import get_resource, save_resource
from backend.app.core.state import State
from backend.app.db.user_data_manager import ensure_session
from backend.app.db.database import get_connection


class AgenticRetrievalTests(unittest.TestCase):
    def setUp(self):
        seed_catalog()
        self.queries = []

        def search(knowledge_ids, query, top_k, city=None, *, previous_queries=()):
            self.queries.append((query, city, list(previous_queries)))
            return [{"content": "资料：" + query, "city": city or "上海", "document_name": "旅游资料",
                     "document_id": "doc-test", "chunk_index": 0, "score": 0.9}]

        self.enterContext(patch("backend.app.admin.knowledge.search_chunks", side_effect=search))
        self.enterContext(patch("backend.app.admin.runtime.mcp_tools", return_value=[]))

    def graph(self, count):
        def assistant(state):
            latest_user = max(index for index, message in enumerate(state["messages"]) if isinstance(message, HumanMessage))
            results = [message for message in state["messages"][latest_user + 1:] if isinstance(message, ToolMessage)]
            if len(results) >= count:
                return {"messages": AIMessage(content="综合资料：" + "\n".join(message.content for message in results))}
            query = "住宿交通" if not results else "亲子景点"
            return {"messages": AIMessage(content="", tool_calls=[
                {"id": f"search-{len(results)}", "name": "search_knowledge", "args": {"query": query}}])}
        builder = StateGraph(State)
        builder.add_node("primary_assistant", assistant)
        builder.add_node("primary_assistant_tools", tool_node([]))
        builder.add_edge(START, "primary_assistant")
        builder.add_conditional_edges("primary_assistant", lambda state: "primary_assistant_tools"
                                     if state["messages"][-1].tool_calls else END)
        builder.add_edge("primary_assistant_tools", "primary_assistant")
        return builder.compile(checkpointer=MemorySaver())

    def config(self):
        session_id = "retrieval-" + uuid.uuid4().hex
        ensure_session(session_id)
        return {"configurable": {"thread_id": session_id}}

    def test_model_reads_first_result_before_retrieving_again(self):
        result = self.graph(2).invoke({"messages": [HumanMessage(content="上海亲子旅游")], "knowledge_search_count": 0},
                                      self.config())
        self.assertEqual([query[0] for query in self.queries], ["住宿交通", "亲子景点"])
        self.assertIn("资料：住宿交通", result["messages"][-1].content)
        self.assertIn("资料：亲子景点", result["messages"][-1].content)
        self.assertTrue(all("上海亲子旅游" in query[2] for query in self.queries))

    def test_four_searches_per_request_even_when_model_keeps_calling(self):
        graph = self.graph(6)
        config = self.config()
        result = graph.invoke({"messages": [HumanMessage(content="上海旅游")], "knowledge_search_count": 0}, config)
        self.assertEqual(len(self.queries), 4)
        self.assertIn("上限", result["messages"][-1].content)
        self.assertEqual(result["knowledge_search_count"], 4)

    def test_invalid_limit_and_blank_query_do_not_search(self):
        target = getattr(lookup, "search_knowledge", None)
        self.assertIsNotNone(target, "缺少模型可调用的知识库检索工具")
        for arguments in ({"query": ""}, {"query": "上海", "top_k": 0}, {"query": "上海", "top_k": 21}):
            with self.subTest(arguments=arguments):
                result = target.invoke(arguments, config={"configurable": {}})
                self.assertIn("错误", json.dumps(result, ensure_ascii=False))
        self.assertEqual(self.queries, [])

    def test_runtime_does_not_query_before_model_decides(self):
        state = {"messages": [HumanMessage(content="上海旅游")], "user_info": ""}
        runtime = assistant_runnable("primary_assistant", None, state)
        runtime.first.invoke(state)
        self.assertEqual(self.queries, [])
        names = [item["function"]["name"] for item in runtime.last.kwargs["tools"]]
        self.assertIn("search_knowledge", names)

    def test_catalog_upgrade_preserves_later_unbinding(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        try:
            self.assertIn("search_knowledge", agent["tool_ids"])
            save_resource("agents", {"tool_ids": [name for name in agent["tool_ids"] if name != "search_knowledge"]},
                          resource_id=agent["id"])
            seed_catalog()
            self.assertNotIn("search_knowledge", get_resource("agents", agent["id"])["tool_ids"])
        finally:
            save_resource("agents", agent, resource_id=agent["id"])

    def test_new_user_request_resets_search_budget(self):
        from backend.app.services import chat_service
        graph = self.graph(6)
        session = {"config": self.config()["configurable"]}
        with patch.object(chat_service, "multi_agentic_graph", graph), patch.object(chat_service, "WEB_APP_AVAILABLE", False):
            asyncio.run(chat_service.process_user_message(session, "上海旅游"))
            asyncio.run(chat_service.process_user_message(session, "再安排一条上海路线"))
        self.assertEqual(len(self.queries), 8)

    def test_disabled_retrieval_tool_does_not_query(self):
        item = get_resource("tools", "search_knowledge", private=True)
        try:
            save_resource("tools", {"enabled": False}, resource_id=item["id"])
            result = self.graph(1).invoke({"messages": [HumanMessage(content="上海旅游")]}, self.config())
            self.assertEqual(self.queries, [])
            self.assertIn("停用", result["messages"][-1].content)
        finally:
            save_resource("tools", item, resource_id=item["id"])

    def test_existing_agent_upgrade_keeps_custom_prompt_and_other_bindings(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        try:
            with get_connection() as conn:
                conn.execute("""UPDATE config_resources SET data=(data-'knowledge_tool_version') ||
                    jsonb_build_object('prompt','管理员自定义提示词','tool_ids','["fetch_user_orders"]'::jsonb)
                    WHERE id='agent-primary_assistant'"""
                )
            seed_catalog()
            updated = get_resource("agents", agent["id"])
            self.assertEqual(updated["prompt"], "管理员自定义提示词")
            self.assertEqual(updated["tool_ids"], ["fetch_user_orders", "search_knowledge"])
        finally:
            save_resource("agents", agent, resource_id=agent["id"])
