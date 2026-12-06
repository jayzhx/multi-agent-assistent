import importlib
import importlib.util
import json
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from qdrant_client import QdrantClient

from backend.app.core.settings import Config
from backend.app.tests.knowledge_support import create_test_index


class RerankTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("backend.app.rag.reranker"), "尚未实现重排序服务")
        self.reranker = importlib.import_module("backend.app.rag.reranker")
        for name, value in {"RERANK_API_KEY": "test-key", "RERANK_BASE_URL": "https://rerank.test/compatible-mode/v1/",
                            "RERANK_MODEL": "test-rerank"}.items():
            self.enterContext(patch.object(Config, name, value, create=True))
        self.items = [{"content": "普通旅游资料", "score": 0.95, "document_id": "first"},
                      {"content": "上海亲子景点", "score": 0.8, "document_id": "second"},
                      {"content": "上海交通信息", "score": 0.7, "document_id": "third"}]
        self.requests = []

    def respond(self, body, status=200):
        def send(client, request, **kwargs):
            self.requests.append(request)
            return httpx.Response(status, request=request, json=body)
        self.enterContext(patch.object(httpx.Client, "send", new=send))

    def test_service_ranks_candidates_and_preserves_source_metadata(self):
        self.respond({"results": [{"index": 0, "relevance_score": 0.1}, {"index": 1, "relevance_score": 0.98}]})
        results = self.reranker.rerank_results("上海亲子游", self.items, limit=2)
        self.assertEqual([item["document_id"] for item in results], ["second", "first"])
        self.assertEqual(results[0]["score"], 0.8)
        self.assertEqual(results[0]["rerank_score"], 0.98)
        self.assertNotIn("rerank_score", self.items[1])
        request = self.requests[0]
        self.assertEqual(str(request.url), "https://rerank.test/compatible-api/v1/reranks")
        self.assertEqual(request.headers["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(request.content), {"model": "test-rerank", "query": "上海亲子游",
                         "documents": ["普通旅游资料", "上海亲子景点", "上海交通信息"], "top_n": 2})
        self.assertLessEqual(request.extensions["timeout"]["read"], 15)

    def test_compatible_api_base_url_is_not_rewritten(self):
        self.respond({"results": [{"index": 2, "relevance_score": 0.99}]})
        with patch.object(Config, "RERANK_BASE_URL", "https://rerank.test/compatible-api/v1"):
            results = self.reranker.rerank_results("交通", self.items, limit=1)
        self.assertEqual(results[0]["document_id"], "third")
        self.assertEqual(str(self.requests[0].url), "https://rerank.test/compatible-api/v1/reranks")

    def test_missing_configuration_keeps_original_order_without_request(self):
        self.respond({})
        for name in ("RERANK_API_KEY", "RERANK_BASE_URL", "RERANK_MODEL"):
            with self.subTest(name=name), patch.object(Config, name, ""):
                self.assertEqual(self.reranker.rerank_results("旅游", self.items, limit=2), self.items[:2])
                self.assertFalse(self.reranker.is_rerank_enabled())
        self.assertEqual(self.requests, [])

    def test_empty_or_single_candidate_skips_request(self):
        self.respond({})
        self.assertEqual(self.reranker.rerank_results("旅游", [], limit=2), [])
        self.assertEqual(self.reranker.rerank_results("旅游", self.items[:1], limit=2), self.items[:1])
        self.assertEqual(self.reranker.rerank_results("旅游", self.items, limit=0), [])
        self.assertEqual(self.requests, [])

    def test_http_error_keeps_original_order(self):
        self.respond({"error": {"message": "unavailable"}}, status=503)
        self.assertEqual(self.reranker.rerank_results("旅游", self.items, limit=2), self.items[:2])

    def test_timeout_keeps_original_order(self):
        with patch.object(httpx.Client, "send", side_effect=httpx.ReadTimeout("timeout")):
            self.assertEqual(self.reranker.rerank_results("旅游", self.items, limit=2), self.items[:2])

    def test_invalid_responses_keep_original_order(self):
        valid = {"index": 0, "relevance_score": 0.1}
        responses = [{}, {"results": []}, {"results": [{"index": 1, "relevance_score": 0.9}]},
                     {"results": [valid, {"index": -1, "relevance_score": 0.9}]},
                     {"results": [valid, {"index": 99, "relevance_score": 0.9}]},
                     {"results": [valid, {"index": True, "relevance_score": 0.9}]},
                     {"results": [valid, {"index": 1, "relevance_score": "invalid"}]},
                     {"results": [valid, {"index": 1, "relevance_score": float("nan")}]},
                     {"results": [{"index": 1, "relevance_score": 0.9}, {"index": 1, "relevance_score": 0.8}]}]
        for body in responses:
            with self.subTest(body=body):
                with patch.object(httpx.Response, "json", return_value=body):
                    self.respond({})
                    self.assertEqual(self.reranker.rerank_results("旅游", self.items, limit=2), self.items[:2])


class FAQRerankTests(unittest.TestCase):
    def test_faq_reranks_all_candidates_before_limit(self):
        with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
            from backend.app.agents.tools import lookup
        hits = [SimpleNamespace(payload={"question": "订单", "answer": "普通资料", "content": "订单"}, score=0.99),
                SimpleNamespace(payload={"question": "如何查看历史记录？", "answer": "进入我的订单页面。", "content": "查看记录"}, score=0.7)]
        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            self.assertEqual(payload["top_n"], 1)
            self.assertEqual(len(payload["documents"]), 2)
            self.assertTrue(any("进入我的订单页面。" in text for text in payload["documents"]))
            return httpx.Response(200, request=request, json={"results": [{"index": 1, "relevance_score": 0.98}]})
        with patch.object(Config, "RERANK_API_KEY", "test-key", create=True), \
                patch.object(Config, "RERANK_BASE_URL", "https://rerank.test/compatible-api/v1", create=True), \
                patch.object(Config, "RERANK_MODEL", "test-rerank", create=True), \
                patch.object(lookup.faq_vectordb, "search", return_value=hits), \
                patch.object(httpx.Client, "send", new=send):
            results = lookup.search_faq.invoke({"query": "订单", "limit": 1})
        self.assertEqual(results[0]["question"], "如何查看历史记录？")
        self.assertEqual(results[0]["similarity"], 0.7)
        self.assertEqual(results[0]["rerank_score"], 0.98)
        self.assertFalse(any(key.startswith("_") for key in results[0]))


class KnowledgeRerankTests(unittest.TestCase):
    def setUp(self):
        from backend.app.admin import knowledge
        from backend.app.admin.storage import save_resource
        self.knowledge = knowledge
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="Payload indexes have no effect in the local Qdrant.*")
        self.index = create_test_index(QdrantClient(":memory:"))
        self.addCleanup(self.index.client.close)
        self.enterContext(patch.object(knowledge, "get_knowledge_index", return_value=self.index))
        for name, value in {"RERANK_API_KEY": "test-key", "RERANK_BASE_URL": "https://rerank.test/compatible-mode/v1",
                            "RERANK_MODEL": "test-rerank"}.items():
            self.enterContext(patch.object(Config, name, value, create=True))
        resource = save_resource("knowledge", {"name": "重排序测试", "status": "active"})
        self.knowledge_id = resource["id"]
        self.addCleanup(self.remove_resource)
        self.first = knowledge.upload_document(self.knowledge_id, "guide.txt", "上海步行路线".encode(), None, "上海")
        knowledge.upload_document(self.knowledge_id, "family.txt", "上海亲子景点".encode(), None, "上海")
        knowledge.upload_document(self.knowledge_id, "other.txt", "厦门景点".encode(), None, "厦门")

    def remove_resource(self):
        from backend.app.db.database import get_connection
        with get_connection() as conn:
            conn.execute("DELETE FROM operation_log WHERE target_id IN (SELECT id FROM knowledge_doc WHERE knowledge_id=%s) OR target_id=%s",
                         (self.knowledge_id, self.knowledge_id))
            conn.execute("DELETE FROM config_resources WHERE id=%s", (self.knowledge_id,))

    def test_knowledge_reranks_expanded_candidates_with_city_filter(self):
        initial = self.index.search("上海旅游", [self.knowledge_id], cities=["上海"], limit=10)
        target = initial[-1].payload["content"]
        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            self.assertEqual(set(payload["documents"]), {"上海步行路线", "上海亲子景点"})
            return httpx.Response(200, request=request, json={"results": [
                {"index": payload["documents"].index(target), "relevance_score": 0.99}]})
        with patch.object(httpx.Client, "send", new=send):
            results = self.knowledge.search_chunks([self.knowledge_id], "上海旅游", top_k=1)
        self.assertEqual([item["content"] for item in results], [target])
        self.assertEqual(results[0]["rerank_score"], 0.99)
        self.assertEqual(results[0]["city"], "上海")

    def test_stale_vectors_are_discarded_before_reranking(self):
        self.index.replace_document(self.knowledge_id, self.first["id"], "上海", ["未提交的正文"])
        def send(client, request, **kwargs):
            self.fail("不能将旧向量正文发给重排序服务；唯一有效候选无需重排")
        with patch.object(httpx.Client, "send", new=send):
            results = self.knowledge.search_chunks([self.knowledge_id], "上海旅游", top_k=1)
        self.assertEqual([item["content"] for item in results], ["上海亲子景点"])

    def test_service_failure_preserves_original_top_result(self):
        initial = self.index.search("上海旅游", [self.knowledge_id], cities=["上海"], limit=1)
        with patch.object(httpx.Client, "send", side_effect=httpx.ReadTimeout("timeout")):
            results = self.knowledge.search_chunks([self.knowledge_id], "上海旅游", top_k=1)
        self.assertEqual([item["content"] for item in results], [initial[0].payload["content"]])
        self.assertNotIn("rerank_score", results[0])

    def test_disabled_reranking_preserves_existing_search(self):
        initial = self.index.search("上海旅游", [self.knowledge_id], cities=["上海"], limit=1)
        def send(client, request, **kwargs):
            self.fail("未配置时不能请求重排序服务")
        with patch.object(Config, "RERANK_API_KEY", ""), patch.object(httpx.Client, "send", new=send):
            results = self.knowledge.search_chunks([self.knowledge_id], "上海旅游", top_k=1)
        self.assertEqual([item["content"] for item in results], [initial[0].payload["content"]])
