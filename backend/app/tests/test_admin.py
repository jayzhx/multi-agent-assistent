import unittest
import uuid
import json
import asyncio
import threading
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.app.api.main import app
from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection
from backend.app.tests.knowledge_support import create_test_index


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="Payload indexes have no effect in the local Qdrant.*")
        self.vector_index = create_test_index()
        self.addCleanup(self.vector_index.client.close)
        self.enterContext(patch("backend.app.admin.knowledge.get_knowledge_index", return_value=self.vector_index, create=True))
        self.suffix = uuid.uuid4().hex[:10]
        self.user = create_user(f"admin-test-{self.suffix}", "test-password")
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        self.resource_ids = []
        self.order_ids = []
        self.extra_user_ids = []

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM config_resources WHERE id = ANY(%s)", (self.resource_ids,))
            conn.execute("DELETE FROM operation_log WHERE actor_id = %s", (self.user["id"],))
            conn.execute("DELETE FROM orders WHERE id = ANY(%s)", (self.order_ids,))
            conn.execute("DELETE FROM user_sessions WHERE user_id = ANY(%s)", (self.extra_user_ids,))
            conn.execute("DELETE FROM users WHERE id = ANY(%s)", (self.extra_user_ids,))
            conn.execute("DELETE FROM user_sessions WHERE user_id = %s", (self.user["id"],))
            conn.execute("DELETE FROM users WHERE id = %s", (self.user["id"],))

    def promote(self):
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles = 1,status = 1 WHERE id = %s", (self.user["id"],))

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
        uploaded = self.client.post(f"/admin/knowledge/{knowledge_id}/documents?filename=policy.md&city=上海",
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
        self.assertEqual(self.client.put(path, json={"status": 2}).status_code, 400)
        self.assertEqual(self.client.put(path, json={"roles": 2}).status_code, 400)

    def test_knowledge_detail_reports_document_and_index_counts(self):
        self.promote()
        document = self.create_knowledge_document("上海", "上海旅游路线")
        response = self.client.get(f"/admin/knowledge/{document['knowledge_id']}")
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["item"]
        self.assertEqual(item["document_count"], 1)
        self.assertEqual(item["chunk_count"], document["chunk_count"])
        self.assertEqual(item["indexed_count"], 1)
        self.assertEqual(item["failed_count"], 0)

    def test_document_detail_paginates_chunks_without_source_bytes(self):
        self.promote()
        document = self.create_knowledge_document("上海", "上海旅游路线\n" * 400)
        path = f"/admin/documents/{document['id']}"
        first = self.client.get(path, params={"page_size": 1})
        self.assertEqual(first.status_code, 200, first.text)
        data = first.json()
        self.assertEqual(data["item"]["id"], document["id"])
        self.assertNotIn("source", data["item"])
        self.assertEqual(data["pagination"]["total"], document["chunk_count"])
        self.assertEqual(len(data["chunks"]), 1)
        self.assertEqual(data["chunks"][0]["chunk_index"], 0)
        second = self.client.get(path, params={"page": 2, "page_size": 1}).json()
        self.assertEqual(second["chunks"][0]["chunk_index"], 1)
        self.assertEqual(self.client.get(path, params={"page": 0}).status_code, 422)
        self.assertEqual(self.client.get("/admin/documents/missing").status_code, 404)
        self.assertEqual(TestClient(app).get(path).status_code, 401)

    def test_knowledge_search_rejects_whitespace_only_query(self):
        self.promote()
        document = self.create_knowledge_document("上海", "上海旅游路线")
        response = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/search",
                                    json={"query": "  \n  "})
        self.assertEqual(response.status_code, 422, response.text)

    def create_knowledge_document(self, city, content, knowledge_id=None):
        if knowledge_id is None:
            response = self.client.post("/admin/knowledge", json={"name": "城市旅游资料"})
            self.assertEqual(response.status_code, 200, response.text)
            knowledge_id = response.json()["item"]["id"]
            self.resource_ids.append(knowledge_id)
        response = self.client.post(f"/admin/knowledge/{knowledge_id}/documents",
                                    params={"filename": "guide.md", "city": city}, content=content.encode("utf-8"),
                                    headers={"Content-Type": "application/octet-stream"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["item"]

    def create_legacy_knowledge_document(self, content, knowledge_id=None):
        """模拟旧版已导入但未标注城市的历史文档。"""
        document = self.create_knowledge_document("历史城市", content, knowledge_id)
        self.vector_index.replace_document(document["knowledge_id"], document["id"], "", [content])
        with get_connection() as conn:
            conn.execute("UPDATE knowledge_doc SET city='' WHERE id=%s", (document["id"],))
        return {**document, "city": ""}

    def test_available_knowledge_cities_only_include_ready_metadata(self):
        from backend.app.admin import knowledge
        available_cities = getattr(knowledge, "available_knowledge_cities", None)
        self.assertIsNotNone(available_cities, "缺少可咨询旅游城市的元数据查询")
        self.assertEqual(available_cities(), [])
        self.promote()
        shanghai = self.create_knowledge_document(" 上海 ", "上海旅游路线")
        self.create_knowledge_document("上海", "上海景点介绍", shanghai["knowledge_id"])
        xiamen = self.create_knowledge_document("厦门", "厦门旅游路线", shanghai["knowledge_id"])
        self.create_legacy_knowledge_document("未标注城市的资料", shanghai["knowledge_id"])
        disabled = self.create_knowledge_document("北京", "北京旅游路线")
        self.client.put(f"/admin/knowledge/{disabled['knowledge_id']}", json={"status": "disabled"})
        for city, status in (("杭州", "failed"), ("南京", "processing"), ("天津", "pending")):
            document = self.create_knowledge_document(city, city + "旅游路线", shanghai["knowledge_id"])
            with get_connection() as conn:
                conn.execute("UPDATE knowledge_doc SET index_status=%s WHERE id=%s", (status, document["id"]))
        self.assertEqual(set(available_cities()), {"上海", "厦门"})
        self.assertEqual(len(available_cities()), 2)
        self.client.delete(f"/admin/documents/{xiamen['id']}")
        self.assertEqual(available_cities(), ["上海"])
        self.client.put(f"/admin/knowledge/{shanghai['knowledge_id']}", json={"status": "disabled"})
        self.assertEqual(available_cities(), [])

    def test_document_upload_requires_a_nonblank_city(self):
        self.promote()
        response = self.client.post("/admin/knowledge", json={"name": "必填城市校验"})
        self.assertEqual(response.status_code, 200, response.text)
        knowledge_id = response.json()["item"]["id"]
        self.resource_ids.append(knowledge_id)
        path = f"/admin/knowledge/{knowledge_id}/documents"
        for city in (None, "", "   ", "\u3000\t"):
            with self.subTest(city=city):
                params = {"filename": "guide.md"}
                if city is not None:
                    params["city"] = city
                response = self.client.post(path, params=params, content="城市旅游攻略".encode("utf-8"),
                                            headers={"Content-Type": "application/octet-stream"})
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(self.client.get(path).json()["items"], [])

    def test_document_city_cannot_be_cleared_on_retry(self):
        self.promote()
        document = self.create_knowledge_document("上海", "上海旅游路线")
        for city in ("", "   ", "\u3000\t"):
            with self.subTest(city=city):
                response = self.client.post(f"/admin/documents/{document['id']}/retry", params={"city": city})
                self.assertEqual(response.status_code, 422, response.text)
                current = self.client.get(f"/admin/documents/{document['id']}").json()
                self.assertEqual(current["item"]["city"], "上海")
                hits = self.vector_index.search("旅游", [document["knowledge_id"]], cities=["上海"])
                self.assertEqual([hit.payload["document_id"] for hit in hits], [document["id"]])

    def test_document_upload_writes_city_and_vectors(self):
        self.promote()
        document = self.create_knowledge_document(" 上海 ", "上海旅游路线")
        self.assertEqual(document.get("city"), "上海")
        hits = self.vector_index.search("旅游", [document["knowledge_id"]], cities=["上海"])
        self.assertEqual([hit.payload["document_id"] for hit in hits], [document["id"]])
        result = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/search", json={"query": "旅游"})
        self.assertEqual(result.json().get("index_type"), "qdrant")

    def test_knowledge_search_filters_city_and_knowledge_with_same_names(self):
        self.promote()
        shanghai = self.create_knowledge_document("上海", "上海旅游路线")
        self.create_knowledge_document("厦门", "厦门旅游路线", shanghai["knowledge_id"])
        self.create_knowledge_document("上海", "其他知识库的上海旅游路线")
        response = self.client.post(f"/admin/knowledge/{shanghai['knowledge_id']}/search",
                                    json={"query": "旅游", "city": "上海", "top_k": 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["document_id"] for item in response.json()["items"]], [shanghai["id"]])
        response = self.client.post(f"/admin/knowledge/{shanghai['knowledge_id']}/search",
                                    json={"query": "旅游", "city": "北京"})
        self.assertEqual(response.json()["items"], [])

    def test_query_city_automatically_limits_bound_knowledge_search(self):
        from backend.app.admin.knowledge import search_chunks
        self.promote()
        shanghai = self.create_knowledge_document("上海", "上海旅游路线")
        self.create_knowledge_document("厦门", "厦门旅游路线", shanghai["knowledge_id"])
        items = search_chunks([shanghai["knowledge_id"]], "上海旅游", 5)
        self.assertEqual([item["document_id"] for item in items], [shanghai["id"]])

    def test_failed_city_does_not_fall_back_to_other_city(self):
        self.promote()
        shanghai = self.create_knowledge_document("上海", "上海旅游路线")
        self.create_knowledge_document("厦门", "厦门旅游路线", shanghai["knowledge_id"])
        with patch.object(self.vector_index.embeddings, "embed_documents", side_effect=RuntimeError("embedding unavailable")):
            self.client.post(f"/admin/documents/{shanghai['id']}/retry")
        response = self.client.post(f"/admin/knowledge/{shanghai['knowledge_id']}/search", json={"query": "上海旅游"})
        self.assertEqual(response.json()["items"], [])

    def test_disabled_city_does_not_fall_back_to_other_bound_knowledge(self):
        from backend.app.admin.knowledge import search_chunks
        self.promote()
        shanghai = self.create_knowledge_document("上海", "上海旅游路线")
        xiamen = self.create_knowledge_document("厦门", "厦门旅游路线")
        self.client.put(f"/admin/knowledge/{shanghai['knowledge_id']}", json={"status": "disabled"})
        items = search_chunks([shanghai["knowledge_id"], xiamen["knowledge_id"]], "上海旅游", 5)
        self.assertEqual(items, [])

    def shared_knowledge_results(self, agent_id, *queries):
        from backend.app.admin.runtime import assistant_runnable, tool_node
        from langchain_core.messages import AIMessage, HumanMessage
        state = {"messages": [HumanMessage(content=query) for query in queries], "user_info": ""}
        runtime = assistant_runnable(agent_id, None, state)
        names = [item["function"]["name"] for item in runtime.last.kwargs["tools"]]
        self.assertIn("search_knowledge", names)
        state["messages"].append(AIMessage(content="", tool_calls=[{
            "id": "knowledge-test", "name": "search_knowledge", "args": {"query": queries[-1] if queries else "旅游资料"}}]))
        node = "primary_assistant_tools" if agent_id == "primary_assistant" else agent_id + "_safe_tools"
        result = tool_node([]).invoke(state, {"metadata": {"langgraph_node": node}})
        return str(result["messages"][-1].content)

    def test_business_agents_share_all_available_knowledge_for_query_city(self):
        self.promote()
        self.create_knowledge_document("上海", "上海住宿资料 SHARED-HOTEL")
        self.create_knowledge_document("上海", "上海游玩资料 SHARED-EXCURSION")
        self.create_knowledge_document("杭州", "杭州旅游资料 OTHER-CITY")
        self.create_legacy_knowledge_document("未指定城市资料 NO-CITY")
        disabled = self.create_knowledge_document("上海", "停用资料 DISABLED-KNOWLEDGE")
        self.client.put(f"/admin/knowledge/{disabled['knowledge_id']}", json={"status": "disabled"})
        failed = self.create_knowledge_document("上海", "索引失败资料 FAILED-DOCUMENT")
        with get_connection() as conn:
            conn.execute("UPDATE knowledge_doc SET index_status='failed' WHERE id=%s", (failed["id"],))
        for agent_id in ("update_flight", "book_hotel", "book_car_rental", "book_excursion"):
            with self.subTest(agent_id=agent_id):
                prompt = self.shared_knowledge_results(agent_id, "上海旅游怎么安排？")
                self.assertIn("SHARED-HOTEL", prompt)
                self.assertIn("SHARED-EXCURSION", prompt)
                for marker in ("OTHER-CITY", "NO-CITY", "DISABLED-KNOWLEDGE", "FAILED-DOCUMENT"):
                    self.assertNotIn(marker, prompt)

    def test_shared_knowledge_uses_latest_conversation_city(self):
        self.promote()
        self.create_knowledge_document("上海", "上海住宿资料 SHANGHAI-CONTEXT")
        self.create_knowledge_document("杭州", "杭州住宿资料 HANGZHOU-CONTEXT")
        cases = [
            (["上海旅游", "住哪里方便？"], ["SHANGHAI-CONTEXT"], ["HANGZHOU-CONTEXT"]),
            (["上海旅游", "改去杭州旅游", "住哪里方便？"], ["HANGZHOU-CONTEXT"], ["SHANGHAI-CONTEXT"]),
            (["上海旅游", "改去杭州旅游"], ["HANGZHOU-CONTEXT"], ["SHANGHAI-CONTEXT"]),
            (["上海和杭州旅游"], ["SHANGHAI-CONTEXT", "HANGZHOU-CONTEXT"], []),
        ]
        for queries, included, excluded in cases:
            with self.subTest(queries=queries):
                prompt = self.shared_knowledge_results("book_hotel", *queries)
                for marker in included:
                    self.assertIn(marker, prompt)
                for marker in excluded:
                    self.assertNotIn(marker, prompt)

    def test_shared_knowledge_without_city_does_not_search_other_cities(self):
        self.promote()
        self.create_knowledge_document("上海", "上海资料 SHANGHAI-ONLY")
        for queries in ([], ["住哪里方便？"], ["北京旅游怎么安排？"]):
            with self.subTest(queries=queries):
                self.assertNotIn("SHANGHAI-ONLY", self.shared_knowledge_results("book_hotel", *queries))

    def test_shared_knowledge_does_not_fall_back_from_disabled_conversation_city(self):
        self.promote()
        self.create_knowledge_document("上海", "上海资料 PREVIOUS-CITY")
        document = self.create_knowledge_document("杭州", "杭州资料 DISABLED-CITY")
        self.client.put(f"/admin/knowledge/{document['knowledge_id']}", json={"status": "disabled"})
        prompt = self.shared_knowledge_results("book_hotel", "上海旅游", "改去杭州", "住哪里方便？")
        self.assertNotIn("PREVIOUS-CITY", prompt)
        self.assertNotIn("DISABLED-CITY", prompt)

    def test_explicit_empty_knowledge_scope_stays_empty(self):
        from backend.app.admin.knowledge import search_chunks
        self.promote()
        self.create_knowledge_document("上海", "上海旅游资料")
        self.assertEqual(search_chunks([], "上海旅游"), [])

    def test_new_city_without_documents_does_not_reuse_earlier_city(self):
        from backend.app.admin.knowledge import search_chunks
        self.promote()
        self.create_knowledge_document("上海", "上海住宿资料 PREVIOUS-SHANGHAI")
        for query in ("北京旅游", "住哪里方便", "成都旅游", "杭州有哪些景点？"):
            with self.subTest(query=query):
                self.assertEqual(search_chunks(None, query, previous_queries=["改去北京旅游", "上海旅游"]), [])

    def test_document_retry_updates_city_without_duplicate_vectors(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        for _ in range(2):
            response = self.client.post(f"/admin/documents/{document['id']}/retry", params={"city": "杭州"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["item"].get("city"), "杭州")
        self.assertEqual(self.vector_index.search("旅游", [document["knowledge_id"]], cities=["上海"]), [])
        hits = self.vector_index.search("旅游", [document["knowledge_id"]], cities=["杭州"])
        self.assertEqual(len(hits), 1)

    def test_embedding_failure_is_persisted_and_retry_recovers(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        with patch.object(self.vector_index.embeddings, "embed_documents", side_effect=RuntimeError("embedding unavailable")):
            response = self.client.post(f"/admin/documents/{document['id']}/retry")
        self.assertEqual(response.status_code, 200, response.text)
        failed = response.json()["item"]
        self.assertEqual(failed["parse_status"], "completed")
        self.assertEqual(failed["index_status"], "failed")
        self.assertGreater(failed["chunk_count"], 0)
        self.assertTrue(failed["error"])
        result = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/search", json={"query": "旅游"})
        self.assertEqual(result.json()["items"], [])
        retried = self.client.post(f"/admin/documents/{document['id']}/retry")
        self.assertEqual(retried.json()["item"]["index_status"], "completed")

    def test_document_delete_failure_preserves_database_record(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        with patch.object(self.vector_index.client, "delete", side_effect=RuntimeError("qdrant unavailable")):
            response = self.client.delete(f"/admin/documents/{document['id']}")
        self.assertEqual(response.status_code, 503, response.text)
        rows = self.client.get(f"/admin/knowledge/{document['knowledge_id']}/documents").json()["items"]
        self.assertEqual([row["id"] for row in rows], [document["id"]])
        self.assertEqual(self.client.delete(f"/admin/documents/{document['id']}").status_code, 200)
        self.assertEqual(self.vector_index.search("旅游", [document["knowledge_id"]]), [])

    def test_knowledge_delete_failure_preserves_knowledge_and_documents(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        with patch.object(self.vector_index.client, "delete", side_effect=RuntimeError("qdrant unavailable")):
            response = self.client.delete(f"/admin/knowledge/{document['knowledge_id']}")
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(self.client.get(f"/admin/knowledge/{document['knowledge_id']}").status_code, 200)
        rows = self.client.get(f"/admin/knowledge/{document['knowledge_id']}/documents").json()["items"]
        self.assertEqual([row["id"] for row in rows], [document["id"]])

    def test_knowledge_delete_removes_only_its_vectors(self):
        self.promote()
        deleted = self.create_knowledge_document("上海", "上海旅游路线")
        retained = self.create_knowledge_document("厦门", "厦门旅游路线")
        response = self.client.delete(f"/admin/knowledge/{deleted['knowledge_id']}")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.vector_index.search("旅游", [deleted["knowledge_id"]]), [])
        hits = self.vector_index.search("旅游", [retained["knowledge_id"]])
        self.assertEqual([hit.payload["document_id"] for hit in hits], [retained["id"]])

    def test_knowledge_rebuild_restores_missing_vectors(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        self.vector_index.delete_knowledge(document["knowledge_id"])
        for _ in range(2):
            response = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/rebuild")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["success"])
        hits = self.vector_index.search("旅游", [document["knowledge_id"]])
        self.assertEqual([hit.payload["document_id"] for hit in hits], [document["id"]])

    def test_rebuild_continues_when_snapshot_document_is_deleted(self):
        from backend.app.admin import knowledge
        self.promote()
        document = self.create_knowledge_document("上海", "第一份旅游路线")
        self.create_knowledge_document("上海", "第二份旅游路线", document["knowledge_id"])
        self.create_knowledge_document("上海", "第三份旅游路线", document["knowledge_id"])
        self.vector_index.delete_knowledge(document["knowledge_id"])
        document_rows = knowledge.document_rows
        surviving_ids = set()

        def stale_snapshot(knowledge_id):
            rows = document_rows(knowledge_id)
            deleted_id = rows[1]["id"]
            knowledge.delete_document(deleted_id, self.user["id"])
            surviving_ids.update(row["id"] for row in rows if row["id"] != deleted_id)
            return rows

        with patch.object(knowledge, "document_rows", side_effect=stale_snapshot):
            response = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/rebuild")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["success"])
        self.assertEqual({item["id"] for item in response.json()["items"]}, surviving_ids)
        hits = self.vector_index.search("旅游", [document["knowledge_id"]])
        self.assertEqual({hit.payload["document_id"] for hit in hits}, surviving_ids)

    def test_knowledge_rebuild_reports_partial_failure(self):
        self.promote()
        ready = self.create_knowledge_document("上海", "可用旅游路线")
        failed = self.create_knowledge_document("厦门", "失败旅游路线", ready["knowledge_id"])
        embed_documents = self.vector_index.embeddings.embed_documents

        def embed(texts):
            if any("失败" in text for text in texts):
                raise RuntimeError("embedding unavailable")
            return embed_documents(texts)

        with patch.object(self.vector_index.embeddings, "embed_documents", side_effect=embed):
            response = self.client.post(f"/admin/knowledge/{ready['knowledge_id']}/rebuild")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["success"])
        states = {item["id"]: item["index_status"] for item in response.json()["items"]}
        self.assertEqual(states, {ready["id"]: "completed", failed["id"]: "failed"})

    def test_vector_search_failure_returns_service_error(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        with patch.object(self.vector_index.client, "query_points", side_effect=RuntimeError("qdrant unavailable")):
            response = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/search", json={"query": "旅游"})
        self.assertEqual(response.status_code, 503, response.text)

    def test_search_excludes_stale_vector_payload(self):
        self.promote()
        document = self.create_knowledge_document("上海", "旅游路线")
        hits = self.vector_index.search("旅游", [document["knowledge_id"]])
        self.assertEqual(len(hits), 1)
        self.vector_index.client.set_payload(collection_name=self.vector_index.collection_name,
                                             payload={"content": "过期资料"}, points=[hits[0].id])
        result = self.client.post(f"/admin/knowledge/{document['knowledge_id']}/search", json={"query": "旅游"})
        self.assertEqual(result.json()["items"], [])

    def test_users_filter_and_update_numeric_status_and_role(self):
        self.promote()
        owner = create_user(f"admin-filter-{self.suffix}", "test-password")
        self.extra_user_ids.append(owner["id"])
        updated = self.client.put(f"/admin/users/{owner['id']}", json={"status": 2, "roles": 1, "reason": "权限测试"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["item"]["status"], 2)
        self.assertEqual(updated.json()["item"]["roles"], 1)
        self.assertIn("created_time", updated.json()["item"])
        filtered = self.client.get("/admin/users", params={"q": self.suffix, "status": 2, "role": 1})
        self.assertEqual(filtered.status_code, 200, filtered.text)
        self.assertEqual([item["id"] for item in filtered.json()["items"]], [owner["id"]])
        detail = self.client.get(f"/admin/users/{owner['id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        events = self.client.get("/admin/audit", params={"actor_id": self.user["id"], "category": "configuration",
                                                       "target_type": "users", "target_id": owner["id"]})
        self.assertEqual(events.status_code, 200, events.text)
        event = events.json()["items"][0]
        self.assertEqual(event["log_type"], "audit")
        self.assertEqual(event["actor_name"], self.user["username"])
        self.assertEqual(event["details"]["before_data"]["status"], 1)
        self.assertEqual(event["details"]["after_data"]["roles"], 1)
        self.assertIn("created_time", event)
        self.assertEqual(self.client.get(f"/admin/audit/{event['id']}").json()["item"]["details"], event["details"])

    def test_long_user_change_reason_is_preserved_in_audit_content(self):
        self.promote()
        owner = create_user(f"admin-reason-{self.suffix}", "test-password")
        self.extra_user_ids.append(owner["id"])
        reason = "权限变更原因" * 60
        response = self.client.put(f"/admin/users/{owner['id']}", json={"status": 2, "reason": reason})
        self.assertEqual(response.status_code, 200, response.text)
        events = self.client.get("/admin/audit", params={"target_type": "users", "target_id": owner["id"]}).json()["items"]
        self.assertEqual(events[0]["title"], reason[:200])
        self.assertEqual(events[0]["content"], reason)
        with get_connection() as conn:
            status = conn.execute("SELECT status FROM users WHERE id=%s", (owner["id"],)).fetchone()[0]
        self.assertEqual(status, 2)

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
            conn.execute("UPDATE users SET status=2 WHERE id=%s", (self.user["id"],))
        self.assertEqual(self.client.get("/admin/me").status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json={"username": self.user["username"], "password": "test-password"}).status_code, 401)

    def test_order_queries_and_details_use_actual_owners(self):
        self.promote()
        order_id, owner = self.create_test_order()
        response = self.client.get("/admin/orders", params={"q": f"ADMIN-TEST-{self.suffix}", "status": 3, "page_size": 1})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["id"] for item in response.json()["items"]], [order_id])
        for item in response.json()["items"]:
            detail = self.client.get(f"/admin/orders/{item['id']}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["item"]["user"]["id"], owner["id"])
            self.assertEqual(detail.json()["item"]["status"], 3)
            self.assertIn("created_time", detail.json()["item"])
            self.assertEqual(detail.json()["item"]["change_requests"], [])

    def create_test_order(self):
        owner = create_user(f"admin-order-owner-{self.suffix}", "test-password")
        self.extra_user_ids.append(owner["id"])
        with get_connection() as conn:
            order_id = conn.execute("""INSERT INTO orders(order_no,user_id,order_type,status,idempotency_key)
                VALUES (%s,%s,'hotel',3,%s) RETURNING id""",
                (f"ADMIN-TEST-{self.suffix}", owner["id"], self.suffix)).fetchone()[0]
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

    def test_admin_can_request_cancellation_for_pending_and_processing_orders(self):
        self.promote()
        order_id, _ = self.create_test_order()
        for status in (1, 2):
            with self.subTest(status=status):
                with get_connection() as conn:
                    conn.execute("UPDATE orders SET status=%s WHERE id=%s", (status, order_id))
                    conn.execute("DELETE FROM pending_actions WHERE session_id=%s", (f"admin-order-{order_id}",))
                with patch("backend.app.api.main.create_approval_instance", new=AsyncMock(return_value=None)):
                    response = self.client.post(f"/admin/orders/{order_id}/cancel-request")
                self.assertEqual(response.status_code, 200, response.text)
                with get_connection() as conn:
                    action = conn.execute("SELECT action FROM pending_actions WHERE session_id=%s AND status='pending'",
                                          (f"admin-order-{order_id}",)).fetchone()
                self.assertEqual(action[0]["tool_calls"][0]["args"]["order_id"], order_id)

    def test_configuration_secrets_are_encrypted_and_masks_preserve_values(self):
        self.promote()
        response = self.client.post("/admin/settings", json={"kind": "integration", "name": "加密测试",
                                   "config": {"password": "encrypted-value"}, "secret": "top-secret"})
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["item"]
        self.resource_ids.append(item["id"])
        with get_connection() as conn:
            row = conn.execute("SELECT data,credentials FROM config_resources WHERE id=%s", (item["id"],)).fetchone()
        self.assertNotIn("encrypted-value", json.dumps(row))
        self.assertNotIn("top-secret", json.dumps(row))
        self.client.put(f"/admin/settings/{item['id']}", json={"config": item["config"]})
        from backend.app.admin.storage import get_resource
        self.assertEqual(get_resource("settings", item["id"], private=True)["config"]["password"], "encrypted-value")

    def test_agent_legacy_knowledge_binding_does_not_restrict_shared_city_search(self):
        from backend.app.admin.runtime import assistant_runnable
        from backend.app.admin.storage import get_resource, save_resource
        from backend.app.agents.assistants.hotel_booking_assistant import book_hotel_runnable
        from langchain_core.messages import HumanMessage
        self.promote()
        knowledge_id = self.client.post("/admin/knowledge", json={"name": "运行时知识测试"}).json()["item"]["id"]
        self.resource_ids.append(knowledge_id)
        self.client.post(f"/admin/knowledge/{knowledge_id}/documents?filename=runtime.txt&city=上海", content="上海运行时知识校验码 RUNTIME-BOUND-2026".encode())
        self.create_knowledge_document("上海", "上海共享资料 RUNTIME-SHARED-2026")
        agent = get_resource("agents", "agent-book_hotel", private=True)
        try:
            updated = self.client.put("/admin/agents/agent-book_hotel", json={"knowledge_base_ids": [knowledge_id]})
            self.assertEqual(updated.status_code, 200, updated.text)
            runtime = assistant_runnable("book_hotel", book_hotel_runnable,
                                         {"messages": [HumanMessage(content="上海运行时知识校验码")], "user_info": ""})
            prompt = self.shared_knowledge_results("book_hotel", "上海运行时知识校验码")
            self.assertIn("RUNTIME-BOUND-2026", str(prompt))
            self.assertIn("RUNTIME-SHARED-2026", str(prompt))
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
