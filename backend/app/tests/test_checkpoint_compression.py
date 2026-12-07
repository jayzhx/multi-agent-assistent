"""验证大检查点减少传输量，并兼容旧会话和敏感节点恢复。"""

import asyncio
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.graph import END, START, StateGraph
from psycopg import sql
from psycopg.types.json import Jsonb

from backend.app.core.state import State
from backend.app.db.checkpoints import PostgresCheckpointer, setup_checkpoint_table
from backend.app.db.database import get_connection


class CheckpointCompressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # 测试只写独立事务中的临时 schema，结束后整体回滚。
        self.connection = get_connection(rows_as_dict=True)
        self.schema = "checkpoint_compression_" + uuid.uuid4().hex
        self.connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
        self.connection.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(self.schema)))
        setup_checkpoint_table(self.connection)
        self.saver = PostgresCheckpointer(conn=self.connection)
        self.config = {"configurable": {"thread_id": "compression-test"}}

    def tearDown(self):
        self.connection.rollback()
        self.connection.close()

    def test_large_checkpoint_reduces_stored_bytes_and_restores_all_state(self):
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {
            "messages": [HumanMessage(content="查询酒店"),
                         AIMessage(content="", tool_calls=[{"id": "call-1", "name": "search_hotels", "args": {}}]),
                         ToolMessage(content="酒店名称、地址、房型和报价。" * 20000, tool_call_id="call-1")],
            "travel_searches": {"search-1": {"raw_text": "完整候选结果" * 10000}},
        }
        original_size = len(self.saver.serde.dumps_typed(checkpoint)[1])
        config = self.saver.put(self.config, checkpoint, {"step": 1}, {})
        self.saver.put_writes(config, [("messages", AIMessage(content="已找到酒店"))], "assistant")
        stored_size = self.connection.execute("SELECT octet_length(checkpoint_data) AS size FROM graph_checkpoints").fetchone()["size"]

        self.assertLess(stored_size, original_size // 10)
        restored = PostgresCheckpointer(conn=self.connection).get_tuple(config)
        self.assertEqual(restored.checkpoint, checkpoint)
        self.assertEqual(restored.pending_writes[0][2].content, "已找到酒店")

    def test_uncompressed_parent_and_new_checkpoint_share_history(self):
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {"messages": [HumanMessage(content="旧会话" * 3000)]}
        value_type, data = self.saver.serde.dumps_typed(checkpoint)
        self.connection.execute("""INSERT INTO graph_checkpoints
            (thread_id, checkpoint_id, checkpoint_type, checkpoint_data, metadata)
            VALUES (%s,%s,%s,%s,%s)""",
            ("compression-test", checkpoint["id"], value_type, data, Jsonb({"step": 1})))
        parent = self.saver.get_tuple(self.config)
        self.assertEqual(parent.checkpoint, checkpoint)

        child = empty_checkpoint()
        child["channel_values"] = {"messages": [HumanMessage(content="新会话" * 3000)]}
        config = self.saver.put(parent.config, child, {"step": 2}, {})
        history = list(PostgresCheckpointer(conn=self.connection).list(self.config))
        self.assertEqual([item.checkpoint for item in history], [child, checkpoint])
        self.assertEqual(history[0].parent_config, parent.config)
        self.assertEqual(self.saver.get_tuple(config).checkpoint, child)

    def test_incompressible_checkpoint_does_not_increase_transfer_size(self):
        checkpoint = empty_checkpoint()
        checkpoint["channel_values"] = {"data": os.urandom(16384)}
        original_size = len(self.saver.serde.dumps_typed(checkpoint)[1])
        config = self.saver.put(self.config, checkpoint, {}, {})
        stored_size = self.connection.execute("SELECT octet_length(checkpoint_data) AS size FROM graph_checkpoints").fetchone()["size"]
        self.assertLessEqual(stored_size, original_size)
        self.assertEqual(self.saver.get_tuple(config).checkpoint, checkpoint)

    async def test_large_graph_resumes_sensitive_node_once_after_reconstruction(self):
        # 此测试共用一个未提交连接，串行执行数据库操作以保持事务嵌套顺序。
        asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=1))
        executed = []

        def execute_tool(state):
            executed.append("call-1")
            return {"messages": [ToolMessage(content="订单已创建", tool_call_id="call-1")]}

        builder = StateGraph(State)
        builder.add_node("assistant", lambda state: {"messages": [AIMessage(content="", tool_calls=[
            {"id": "call-1", "name": "book_hotel", "args": {"hotel_id": 1}}
        ])]})
        builder.add_node("sensitive_tools", execute_tool)
        builder.add_edge(START, "assistant")
        builder.add_edge("assistant", "sensitive_tools")
        builder.add_edge("sensitive_tools", END)
        graph = builder.compile(checkpointer=self.saver, interrupt_before=["sensitive_tools"])
        content = "保留完整的历史查询结果。" * 10000
        events = [event async for event in graph.astream_events(
            {"messages": [HumanMessage(content=content)]}, self.config, version="v2")]
        self.assertTrue(events)
        self.assertEqual(executed, [])

        graph = builder.compile(checkpointer=PostgresCheckpointer(conn=self.connection), interrupt_before=["sensitive_tools"])
        self.assertEqual((await graph.aget_state(self.config)).next, ("sensitive_tools",))
        result = await graph.ainvoke(None, self.config)
        self.assertEqual(executed, ["call-1"])
        self.assertEqual(result["messages"][0].content, content)
        self.assertEqual(result["messages"][-1].content, "订单已创建")
        self.assertEqual(graph.get_state(self.config).next, ())
