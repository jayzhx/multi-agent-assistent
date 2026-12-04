import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from langchain_core.messages import AIMessage
from psycopg.types.json import Jsonb

with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.agents.assistants.primary_assistant import primary_assistant_runnable
    from backend.app.agents import tools as agent_tools
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import assistant_runnable, tool_node
from backend.app.admin.storage import get_resource, save_resource
from backend.app.core.auth_manager import create_user
from backend.app.db.database import get_connection
from backend.app.db.user_data_manager import set_pending_action, sync_session_identity


class PrimaryArchitectureTests(unittest.TestCase):
    def setUp(self):
        seed_catalog()

    def tool_names(self, runnable):
        return {item["function"]["name"] for item in runnable.last.kwargs["tools"]}

    def test_primary_default_and_runtime_expose_only_eight_tools(self):
        expected = {"search_faq", "fetch_user_orders", "fetch_order_detail", "fetch_pending_action",
                    "ToFlightBookingAssistant", "ToHotelBookingAssistant", "ToBookCarRental", "ToBookExcursion"}
        state = {"messages": [], "user_info": ""}
        self.assertEqual(self.tool_names(primary_assistant_runnable), expected)
        self.assertEqual(self.tool_names(assistant_runnable("primary_assistant", None, state)), expected)
        for agent_id in ("update_flight", "book_hotel", "book_car_rental", "book_excursion"):
            with self.subTest(agent_id=agent_id):
                runnable = assistant_runnable(agent_id, None, state)
                self.assertIn("search_knowledge", self.tool_names(runnable))

    def test_primary_intro_refreshes_cities_from_metadata_for_all_prompt_paths(self):
        state = {"messages": [], "user_info": ""}
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        save_resource("agents", {"prompt": "管理员自定义出行助手，当前时间：{time}。"}, resource_id=agent["id"])
        runnables = [primary_assistant_runnable,
                     assistant_runnable("primary_assistant", None, state),
                     assistant_runnable("primary_assistant", None, state, read_only=True)]
        with patch("backend.app.admin.runtime.get_resource", side_effect=HTTPException(404)):
            runnables.append(assistant_runnable("primary_assistant", None, state, read_only=True))
        for index, runnable in enumerate(runnables):
            with self.subTest(path=index), patch("backend.app.admin.knowledge.available_knowledge_cities",
                    side_effect=[["上海", "厦门"], ["广州"], []], create=True):
                first = runnable.first.invoke(state).to_messages()[0].content
                second = runnable.first.invoke(state).to_messages()[0].content
                empty = runnable.first.invoke(state).to_messages()[0].content
                self.assertIn("当前可咨询上海、厦门的相关旅游攻略，其他城市暂不支持～", first)
                self.assertIn("当前可咨询广州的相关旅游攻略，其他城市暂不支持～", second)
                self.assertNotIn("上海", second)
                self.assertNotIn("厦门", second)
                self.assertIn("当前暂无可咨询的城市旅游攻略～", empty)

    def test_business_prompts_do_not_load_intro_city_metadata(self):
        state = {"messages": [], "user_info": ""}
        with patch("backend.app.admin.knowledge.available_knowledge_cities",
                   side_effect=AssertionError("业务助手不应额外加载介绍城市"), create=True):
            runnable = assistant_runnable("book_hotel", None, state)
            self.assertTrue(runnable.first.invoke(state).to_messages()[0].content)

    def test_primary_cannot_expose_or_execute_legacy_domain_binding(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        save_resource("agents", {"tool_ids": agent["tool_ids"] + ["search_knowledge", "cancel_hotel"]},
                      resource_id=agent["id"])
        state = {"messages": [AIMessage(content="", tool_calls=[
            {"id": "wrong-role", "name": "search_knowledge", "args": {"query": "上海旅游"}}])], "user_info": ""}
        runnable = assistant_runnable("primary_assistant", None, state)
        self.assertNotIn("search_knowledge", self.tool_names(runnable))
        self.assertNotIn("cancel_hotel", self.tool_names(runnable))
        with patch("backend.app.admin.knowledge.search_chunks", side_effect=AssertionError("不应执行旅游检索")):
            result = tool_node([]).invoke(state, {"metadata": {"langgraph_node": "primary_assistant_tools"}})
        self.assertEqual(result["messages"][0].status, "error")
        self.assertIn("职责", result["messages"][0].content)

    def test_pending_mode_exposes_only_four_read_tools(self):
        runnable = assistant_runnable("primary_assistant", None, {"messages": [], "user_info": ""}, read_only=True)
        self.assertEqual(self.tool_names(runnable),
                         {"search_faq", "fetch_user_orders", "fetch_order_detail", "fetch_pending_action"})

    def test_entry_does_not_fetch_flights_before_a_business_request(self):
        from backend.app.agents.graph import user_info
        with patch("backend.app.agents.graph.fetch_user_flight_information", create=True) as fetch:
            fetch.invoke.side_effect = AssertionError("系统咨询不应预读航班")
            self.assertEqual(user_info({"messages": []}, {}), {"user_info": "", "knowledge_search_count": 0})

    def test_excursion_exposes_consultation_without_unsupported_booking_tools(self):
        state = {"messages": [], "user_info": ""}
        runnable = assistant_runnable("book_excursion", None, state)
        names = self.tool_names(runnable)
        self.assertIn("search_knowledge", names)
        self.assertFalse(names & {"search_trip_recommendations", "book_excursion", "update_excursion", "cancel_excursion"})

    def test_excursion_cannot_bind_or_execute_other_business_writes(self):
        from backend.app.admin.routes import validate_resource
        agent = get_resource("agents", "agent-book_excursion", private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        with self.assertRaises(HTTPException):
            validate_resource("agents", {"tool_ids": agent["tool_ids"] + ["book_hotel"]}, agent)
        save_resource("agents", {"tool_ids": agent["tool_ids"] + ["book_hotel"]}, resource_id=agent["id"])
        state = {"messages": [AIMessage(content="", tool_calls=[{
            "id": "consultation-write", "name": "book_hotel", "args": {"hotel_id": 1}}])], "user_info": ""}
        self.assertNotIn("book_hotel", self.tool_names(assistant_runnable("book_excursion", None, state)))
        result = tool_node([]).invoke(state, {"metadata": {"langgraph_node": "book_excursion_safe_tools"}})
        self.assertEqual(result["messages"][0].status, "error")
        self.assertIn("职责", result["messages"][0].content)

    def test_admin_rejects_role_violations_from_both_binding_directions(self):
        from backend.app.admin.routes import validate_resource
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        with self.assertRaises(HTTPException):
            validate_resource("agents", {"tool_ids": ["search_knowledge"]}, agent)
        item = get_resource("tools", "search_knowledge", private=True)
        with self.assertRaises(HTTPException):
            validate_resource("tools", {"agent_ids": [agent["id"]]}, item)

    def test_catalog_migrates_old_bindings_once_and_preserves_custom_configuration(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        query_tool = get_resource("tools", "fetch_user_orders", private=True)
        self.addCleanup(save_resource, "tools", query_tool, resource_id=query_tool["id"])
        save_resource("tools", {"approval_policy": "always"}, resource_id=query_tool["id"])
        with get_connection() as conn:
            conn.execute("""UPDATE config_resources SET data=(data-'primary_architecture_version') || %s
                WHERE id='agent-primary_assistant'""", (Jsonb({
                    "prompt": "管理员自定义问候语", "tool_ids": ["search_knowledge", "lookup_policy", "fetch_user_orders"],
                }),))
        seed_catalog()
        updated = get_resource("agents", agent["id"])
        self.assertEqual(set(updated["tool_ids"]), {"search_faq", "fetch_user_orders", "fetch_pending_action"})
        self.assertEqual(updated["prompt"], "管理员自定义问候语")
        self.assertEqual(updated["model_id"], agent["model_id"])
        self.assertEqual(get_resource("tools", query_tool["id"])["approval_policy"], "never")
        for name in ("search_knowledge", "lookup_policy"):
            self.assertNotIn(agent["id"], get_resource("tools", name)["agent_ids"])
        save_resource("agents", {"tool_ids": ["fetch_user_orders"]}, resource_id=agent["id"])
        seed_catalog()
        self.assertEqual(get_resource("agents", agent["id"])["tool_ids"], ["fetch_user_orders"])


class PendingActionToolTests(unittest.TestCase):
    def setUp(self):
        self.product_ids = []
        self.user = create_user("pending-query-" + uuid.uuid4().hex[:12], "test-password")
        self.session_id = "pending-query-" + uuid.uuid4().hex
        self.config = {"configurable": {"thread_id": self.session_id, "user_id": self.user["id"]}}
        sync_session_identity(self.session_id, self.user, self.config["configurable"])
        self.addCleanup(self.cleanup)

    def cleanup(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (self.user["id"],))
            conn.execute("DELETE FROM users WHERE id=%s", (self.user["id"],))
            conn.execute("DELETE FROM products WHERE id=ANY(%s)", (self.product_ids,))

    def create_hotel_action(self):
        with get_connection() as conn:
            product_id = conn.execute("""INSERT INTO products(product_code,product_type,name,price)
                VALUES (%s,'hotel','摘要只读酒店',360) RETURNING id""",
                ("SUMMARY-" + uuid.uuid4().hex.upper(),)).fetchone()[0]
            self.product_ids.append(product_id)
            conn.execute("""INSERT INTO hotel_products(product_id,location,room_type,checkin_date,checkout_date)
                VALUES (%s,'上海','标准间','2027-01-10','2027-01-12')""", (product_id,))
        set_pending_action(self.session_id, {"tool_calls": [{
            "id": "summary", "name": "book_hotel", "args": {"hotel_id": product_id}}]})
        return product_id

    def test_pending_summary_uses_a_read_only_database_transaction(self):
        self.create_hotel_action()

        def readonly_connection():
            conn = get_connection()
            conn.read_only = True
            return conn

        with patch("backend.app.integrations.feishu.approval_summary.get_connection", readonly_connection):
            result = self.target().invoke({}, config=self.config)
        self.assertTrue(result["pending_action"]["details_available"])
        self.assertIn("摘要只读酒店", str(result))

    def test_pending_metadata_survives_a_deactivated_product(self):
        product_id = self.create_hotel_action()
        with get_connection() as conn:
            conn.execute("UPDATE products SET active=FALSE WHERE id=%s", (product_id,))
        result = self.target().invoke({}, config=self.config)
        self.assertEqual(result["pending_action"]["status"], "pending")
        self.assertFalse(result["pending_action"]["details_available"])
        self.assertIn("详情暂不可用", result["pending_action"]["approval_summary"])

    def target(self):
        target = getattr(agent_tools, "fetch_pending_action", None)
        self.assertIsNotNone(target, "缺少主助手待审批只读查询工具")
        return target

    def test_pending_query_is_read_only_and_returns_public_summary(self):
        set_pending_action(self.session_id, {"tool_calls": [{
            "id": "query-only", "name": "custom_readable_action", "args": {"城市": "上海", "api_key": "private-value"}}]})
        with get_connection() as conn:
            before = conn.execute("SELECT * FROM pending_actions WHERE session_id=%s", (self.session_id,)).fetchall()
        result = self.target().invoke({}, config=self.config)
        self.assertIsNotNone(result["pending_action"])
        self.assertIn("上海", str(result))
        self.assertNotIn("private-value", str(result))
        self.assertNotIn("tool_calls", result["pending_action"])
        with get_connection() as conn:
            after = conn.execute("SELECT * FROM pending_actions WHERE session_id=%s", (self.session_id,)).fetchall()
        self.assertEqual(before, after)

    def test_pending_query_does_not_accept_foreign_session_identity(self):
        owner = create_user("pending-owner-" + uuid.uuid4().hex[:12], "test-password")
        self.addCleanup(self.delete_other_user, owner["id"])
        other_session = "foreign-" + uuid.uuid4().hex
        sync_session_identity(other_session, owner, {"user_id": owner["id"]})
        set_pending_action(other_session, {"tool_calls": []})
        config = {"configurable": {"thread_id": other_session, "user_id": self.user["id"]}}
        with self.assertRaisesRegex(ValueError, "不属于当前用户"):
            self.target().invoke({}, config=config)

    def delete_other_user(self, user_id):
        with get_connection() as conn:
            conn.execute("DELETE FROM user_sessions WHERE user_id=%s", (user_id,))
            conn.execute("DELETE FROM users WHERE id=%s", (user_id,))

    def test_pending_query_returns_empty_without_creating_any_action(self):
        self.assertIsNone(self.target().invoke({}, config=self.config)["pending_action"])
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM pending_actions WHERE session_id=%s",
                                          (self.session_id,)).fetchone()[0], 0)
