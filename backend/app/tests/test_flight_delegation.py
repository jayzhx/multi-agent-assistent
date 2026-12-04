import unittest
from types import SimpleNamespace
from unittest.mock import patch

from psycopg.types.json import Jsonb

with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.agents.assistants.flight_booking_assistant import update_flight_runnable
    from backend.app.agents.assistants.primary_assistant import primary_assistant_runnable
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import assistant_runnable
from backend.app.admin.storage import get_resource, save_resource
from backend.app.db.database import get_connection


class FlightDelegationTests(unittest.TestCase):
    def setUp(self):
        seed_catalog()

    def test_primary_exposes_delegation_while_flight_assistant_exposes_search(self):
        state = {"messages": [], "user_info": ""}
        for agent_id, original in (("primary_assistant", primary_assistant_runnable),
                                   ("update_flight", update_flight_runnable)):
            with self.subTest(agent_id=agent_id):
                for runnable in (original, assistant_runnable(agent_id, original, state)):
                    tools = {item["function"]["name"]: item["function"]
                             for item in runnable.last.kwargs["tools"]}
                    if agent_id == "primary_assistant":
                        self.assertNotIn("search_flights", tools)
                        self.assertIn("ToFlightBookingAssistant", tools)
                        self.assertIn("查询", tools["ToFlightBookingAssistant"]["description"])
                    else:
                        self.assertIn("search_flights", tools)

    def test_catalog_upgrade_migrates_old_flight_binding_and_prompt(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        tool = get_resource("tools", "search_flights", private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        self.addCleanup(save_resource, "tools", tool, resource_id=tool["id"])
        legacy_prompt = (
            "管理员自定义前缀\n"
            "你的主要职责是查询国内航班信息、航司政策以及相关出行服务信息，以回答客户的问题。\n"
            "- 航班预订/改签/取消 → ToFlightBookingAssistant\n"
            "1. 使用 search_flights 检查当前预订\n"
            "管理员自定义后缀"
        )
        with get_connection() as conn:
            conn.execute("""UPDATE config_resources SET data=(data-'flight_delegation_version') || %s
                WHERE id='agent-primary_assistant'""", (Jsonb({
                    "prompt": legacy_prompt, "tool_ids": ["fetch_user_orders", "search_flights"],
                }),))
        save_resource("tools", {"agent_ids": ["agent-primary_assistant", "agent-update_flight"]},
                      resource_id=tool["id"])

        seed_catalog()

        updated = get_resource("agents", agent["id"])
        self.assertEqual(updated["tool_ids"], ["fetch_user_orders"])
        self.assertNotIn("search_flights", updated["prompt"])
        self.assertIn("航班查询/预订/改签/取消 → ToFlightBookingAssistant", updated["prompt"])
        self.assertTrue(updated["prompt"].startswith("管理员自定义前缀\n"))
        self.assertTrue(updated["prompt"].endswith("\n管理员自定义后缀"))
        self.assertEqual(get_resource("tools", tool["id"])["agent_ids"], ["agent-update_flight"])
        self.assertEqual(updated["model_id"], agent["model_id"])

        save_resource("agents", {"prompt": "管理员后续自定义提示词"}, resource_id=agent["id"])
        customized = get_resource("agents", agent["id"])
        seed_catalog()
        self.assertEqual(get_resource("agents", agent["id"]), customized)
