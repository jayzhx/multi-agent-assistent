import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
    from backend.app.agents.assistants.primary_assistant import primary_assistant
    from backend.app.admin.runtime import assistant_runnable
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.storage import get_resource, save_resource


class TourismCityScopeTests(unittest.TestCase):
    def setUp(self):
        seed_catalog()
        self.model_reply = RunnableLambda(lambda _: AIMessage(content="继续按原流程处理请求。"))
        model = self.enterContext(patch("langchain_openai.ChatOpenAI")).return_value
        model.bind_tools.return_value = self.model_reply
        self.enterContext(patch("backend.app.agents.assistants.assistant_base.llm", model))

    def state(self, question="目前你能查询哪些城市的旅游攻略"):
        return {"messages": [HumanMessage(content="你是谁"),
                AIMessage(content="目前可咨询厦门、广州、深圳三个城市的旅游攻略。"),
                HumanMessage(content=question)], "user_info": ""}

    def test_existing_conversation_uses_current_cities_in_normal_and_readonly_modes(self):
        state = self.state()
        for read_only in (False, True):
            with self.subTest(read_only=read_only), patch(
                    "backend.app.admin.knowledge.available_knowledge_cities",
                    return_value=["厦门", "广州", "杭州", "深圳"]):
                if read_only:
                    reply = assistant_runnable("primary_assistant", None, state, read_only=True).invoke(state)
                else:
                    reply = primary_assistant(state)["messages"]
                self.assertEqual(reply.content, "当前可咨询厦门、广州、杭州、深圳的相关旅游攻略，其他城市暂不支持～")
                self.assertEqual(reply.tool_calls, [])

    def test_reused_runnable_refreshes_added_disabled_and_empty_city_lists(self):
        state = self.state()
        runnable = assistant_runnable("primary_assistant", None, state)
        with patch("backend.app.admin.knowledge.available_knowledge_cities",
                   side_effect=[["厦门", "杭州"], ["杭州"], []]):
            self.assertEqual(runnable.invoke(state).content, "当前可咨询厦门、杭州的相关旅游攻略，其他城市暂不支持～")
            self.assertEqual(runnable.invoke(state).content, "当前可咨询杭州的相关旅游攻略，其他城市暂不支持～")
            self.assertEqual(runnable.invoke(state).content, "当前暂无可咨询的城市旅游攻略～")

    def test_scope_question_variants_use_live_metadata(self):
        questions = ["目前你能查询哪些城市的旅游攻略", "现在支持哪些城市的攻略？", "你能查哪几个城市的攻略？",
                     "可以咨询哪些城市的旅游资料", "旅游攻略支持哪些城市", "旅游攻略支持的城市有哪些？",
                     "目前支持旅游攻略查询的城市有哪些", "目前有哪些城市可以查询旅游攻略", "请列出旅游攻略城市列表。"]
        with patch("backend.app.admin.knowledge.available_knowledge_cities", return_value=["杭州"]):
            for question in questions:
                with self.subTest(question=question):
                    state = self.state(question)
                    reply = assistant_runnable("primary_assistant", None, state).invoke(state)
                    self.assertEqual(reply.content, "当前可咨询杭州的相关旅游攻略，其他城市暂不支持～")

    def test_business_and_mixed_requests_keep_the_original_model_path(self):
        questions = ["帮我规划杭州三日游", "杭州攻略有哪些景点", "杭州和深圳哪个更适合旅游",
                     "有哪些城市有直飞杭州的航班", "目前你能查询哪些城市的旅游攻略，顺便帮我订酒店",
                     "列出有攻略的城市，并查询我的订单", "请把‘目前你能查询哪些城市的旅游攻略’翻译成英文"]
        with patch("backend.app.admin.knowledge.available_knowledge_cities", return_value=["杭州"]):
            for question in questions:
                with self.subTest(question=question):
                    state = self.state(question)
                    reply = assistant_runnable("primary_assistant", None, state).invoke(state)
                    self.assertEqual(reply.content, "继续按原流程处理请求。")

    def test_tool_results_and_business_assistants_are_not_intercepted(self):
        state = self.state()
        state["messages"].append(ToolMessage(content="继续处理工具结果", tool_call_id="scope-tool"))
        with patch("backend.app.admin.knowledge.available_knowledge_cities", return_value=["杭州"]):
            reply = assistant_runnable("primary_assistant", None, state).invoke(state)
            self.assertEqual(reply.content, "继续按原流程处理请求。")
            state = self.state()
            reply = assistant_runnable("book_excursion", None, state).invoke(state)
            self.assertEqual(reply.content, "继续按原流程处理请求。")

    def test_missing_admin_configuration_still_uses_live_metadata(self):
        state = self.state()
        for read_only in (False, True):
            with self.subTest(read_only=read_only), patch(
                    "backend.app.admin.runtime.get_resource", side_effect=HTTPException(404)), patch(
                    "backend.app.admin.knowledge.available_knowledge_cities", return_value=["杭州"]):
                runnable = assistant_runnable("primary_assistant", self.model_reply, state, read_only=read_only)
                self.assertEqual(runnable.invoke(state).content, "当前可咨询杭州的相关旅游攻略，其他城市暂不支持～")

    def test_disabled_agent_and_model_still_block_city_scope_queries(self):
        agent = get_resource("agents", "agent-primary_assistant", private=True)
        setting = get_resource("settings", agent["model_id"], private=True)
        self.addCleanup(save_resource, "agents", agent, resource_id=agent["id"])
        self.addCleanup(save_resource, "settings", setting, resource_id=setting["id"])
        state = self.state()
        save_resource("agents", {"enabled": False}, resource_id=agent["id"])
        self.assertEqual(assistant_runnable("primary_assistant", None, state).invoke(state).content,
                         "该智能体已停用，请联系管理员。")
        save_resource("agents", {"enabled": True}, resource_id=agent["id"])
        save_resource("settings", {"enabled": False}, resource_id=setting["id"])
        self.assertEqual(assistant_runnable("primary_assistant", None, state).invoke(state).content,
                         "模型服务已停用，请联系管理员。")
