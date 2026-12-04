import unittest
import uuid

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from backend.app.core.state import State


class GraphPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def test_database_initialization_is_idempotent_with_checkpoint_tables(self):
        from backend.app.scripts.setup_database import init_database, verify_database
        init_database()
        init_database()
        self.assertTrue(verify_database())

    def build_graph(self):
        from backend.app.db.checkpoints import PostgresCheckpointer
        builder = StateGraph(State)
        builder.add_node("assistant", lambda state: {"messages": AIMessage(content="", tool_calls=[
            {"id": "call-hotel", "name": "book_hotel", "args": {"hotel_id": 1}}
        ])})
        builder.add_node("sensitive", lambda state: {"messages": AIMessage(content="已执行")})
        builder.add_edge(START, "assistant")
        builder.add_edge("assistant", "sensitive")
        builder.add_edge("sensitive", END)
        return builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=["sensitive"])

    def test_recreated_graph_restores_pending_node_and_messages(self):
        from backend.app.db.checkpoints import close_checkpointers
        config = {"configurable": {"thread_id": "persist-" + uuid.uuid4().hex}}
        graph = self.build_graph()
        graph.invoke({"messages": [HumanMessage(content="请预订酒店")]}, config)
        close_checkpointers()
        graph = self.build_graph()
        snapshot = graph.get_state(config)
        self.assertEqual(snapshot.next, ("sensitive",))
        self.assertEqual(snapshot.values["messages"][0].content, "请预订酒店")
        self.assertEqual(snapshot.values["messages"][-1].tool_calls[0]["id"], "call-hotel")
        self.assertEqual(graph.get_state({"configurable": {"thread_id": uuid.uuid4().hex}}).values, {})
        result = graph.invoke(None, config)
        self.assertEqual(result["messages"][-1].content, "已执行")

    async def test_async_stream_and_sync_read_share_persisted_state(self):
        from backend.app.db.checkpoints import close_checkpointers
        config = {"configurable": {"thread_id": "async-persist-" + uuid.uuid4().hex}}
        graph = self.build_graph()
        events = [event async for event in graph.astream_events(
            {"messages": [HumanMessage(content="异步预订")]}, config, version="v2")]
        self.assertTrue(events)
        close_checkpointers()
        graph = self.build_graph()
        snapshot = await graph.aget_state(config)
        self.assertEqual(snapshot.next, ("sensitive",))
        result = await graph.ainvoke(None, config)
        self.assertEqual(result["messages"][-1].content, "已执行")
        self.assertEqual(graph.get_state(config).next, ())
