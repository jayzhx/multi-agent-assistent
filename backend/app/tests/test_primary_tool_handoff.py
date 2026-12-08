import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.app.core.state import State

# 导入图时屏蔽向量服务检查，测试只验证本地转交和执行流程。
with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.agents import graph as agent_graph
    from backend.app.agents.tools.cars import cars_vectordb, search_car_rentals
    from backend.app.admin.runtime import tool_node


class PrimaryToolHandoffTests(unittest.TestCase):
    def build_graph(self, call, business_node, business_assistant):
        builder = StateGraph(State)
        builder.add_node("primary_assistant", lambda state: {"messages": [AIMessage(content="", tool_calls=[call])]})
        entry_node = "enter_" + business_node
        builder.add_node(entry_node, agent_graph.builder.nodes[entry_node].runnable)
        builder.add_node(business_node, business_assistant)
        builder.add_edge(START, "primary_assistant")
        builder.add_conditional_edges("primary_assistant", agent_graph.route_primary_assistant,
                                      {entry_node: entry_node, "primary_assistant_tools": END})
        builder.add_edge(entry_node, business_node)
        return builder

    def test_car_search_handoff_executes_query_with_original_context(self):
        arguments = {"query": "广州天河体育中心五人租车", "location": "广州"}
        call = {"id": "wrong-car-role", "name": "search_car_rentals", "args": arguments}

        def car_assistant(state):
            message = state["messages"][-1]
            if message.name == "search_car_rentals":
                return {"messages": [AIMessage(content="查询完成，暂时没有可用车辆。")]}
            self.assertIn("尚未执行", message.content)
            self.assertEqual(state["messages"][-2].tool_calls[0]["args"], arguments)
            return {"messages": [AIMessage(content="", tool_calls=[{**call, "id": "car-search"}])]}

        builder = self.build_graph(call, "book_car_rental", car_assistant)
        builder.add_node("book_car_rental_safe_tools", tool_node([search_car_rentals]))
        builder.add_conditional_edges("book_car_rental", agent_graph.route_book_car_rental,
                                      {"book_car_rental_safe_tools": "book_car_rental_safe_tools", END: END})
        builder.add_edge("book_car_rental_safe_tools", "book_car_rental")
        with patch("backend.app.admin.runtime.check_tool_enabled"), patch("backend.app.admin.runtime.mcp_tools", return_value=[]), \
                patch.object(cars_vectordb, "search", return_value=[]) as search:
            result = builder.compile().invoke({"messages": [HumanMessage(content="今天中午取车，明天归还，五个人。")]})
        search.assert_called_once_with(arguments["query"], limit=20)
        self.assertEqual(result["messages"][-1].content, "查询完成，暂时没有可用车辆。")
        self.assertTrue(any(isinstance(message, ToolMessage) and message.name == "search_car_rentals"
                            and message.status == "success" for message in result["messages"]))

    def test_flight_handoff_reaches_business_approval_before_booking(self):
        call = {"id": "wrong-flight-role", "name": "book_flight", "args": {"flight_id": 123}}

        def flight_assistant(state):
            self.assertIn("尚未执行", state["messages"][-1].content)
            self.assertIn("报价", state["messages"][-1].content)
            return {"messages": [AIMessage(content="", tool_calls=[{**call, "id": "flight-booking"}])]}

        builder = self.build_graph(call, "update_flight", flight_assistant)
        booking = Mock(return_value={"messages": []})
        builder.add_node("update_flight_sensitive_tools", booking)
        builder.add_conditional_edges("update_flight", agent_graph.route_update_flight,
                                      {"update_flight_sensitive_tools": "update_flight_sensitive_tools", END: END})
        builder.add_edge("update_flight_sensitive_tools", END)
        graph = builder.compile(checkpointer=MemorySaver(), interrupt_before=["update_flight_sensitive_tools"])
        config = {"configurable": {"thread_id": "flight-handoff"}}
        with patch("backend.app.admin.runtime.get_resource", side_effect=AssertionError("预订工具应使用现有审批规则")):
            graph.invoke({"messages": [HumanMessage(content="预订刚才选中的航班。")]}, config)
        booking.assert_not_called()
        self.assertEqual(graph.get_state(config).next, ("update_flight_sensitive_tools",))

    def test_unknown_tool_keeps_existing_rejection_route(self):
        call = {"id": "unknown-tool", "name": "unknown_booking", "args": {}}
        state = {"messages": [AIMessage(content="", tool_calls=[call])]}
        self.assertEqual(agent_graph.route_primary_assistant(state), "primary_assistant_tools")

    def test_tool_failure_records_error_in_audit(self):
        call = {"id": "failed-query", "name": "search_car_rentals", "args": {"query": "广州租车"}}
        state = {"messages": [AIMessage(content="", tool_calls=[call])]}
        with patch("backend.app.admin.runtime.check_tool_enabled", side_effect=ValueError("租车服务暂时不可用")), \
                patch("backend.app.admin.runtime.mcp_tools", return_value=[]), \
                patch("backend.app.admin.runtime.get_connection"), patch("backend.app.admin.runtime.audit") as audit:
            result = tool_node([]).invoke(state, {"metadata": {"langgraph_node": "book_car_rental_safe_tools"}})
        message = result["messages"][0]
        self.assertEqual(message.status, "error")
        self.assertIn("查询未完成", message.content)
        self.assertIn("租车服务暂时不可用", audit.call_args.kwargs["details"]["error"])


if __name__ == "__main__":
    unittest.main()
