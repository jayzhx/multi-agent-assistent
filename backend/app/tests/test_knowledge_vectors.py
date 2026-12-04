import json
import unittest
import warnings
from unittest.mock import patch

import httpx
from qdrant_client import QdrantClient

from backend.app.core.settings import Config
from backend.app.tests.knowledge_support import create_test_index


class KnowledgeVectorTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="Payload indexes have no effect in the local Qdrant.*")
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.index = create_test_index(self.client)

    def test_city_and_knowledge_filters_are_combined(self):
        self.index.replace_document("travel-a", "shanghai", "上海", ["上海外滩"])
        self.index.replace_document("travel-a", "xiamen", "厦门", ["厦门鼓浪屿"])
        self.index.replace_document("travel-b", "private", "上海", ["其他知识库的上海资料"])
        hits = self.index.search("旅游", ["travel-a"], cities=["上海"], limit=10)
        self.assertEqual([hit.payload["content"] for hit in hits], ["上海外滩"])

    def test_rebuild_removes_surplus_chunks_and_preserves_other_documents(self):
        self.index.replace_document("travel", "guide", "上海", ["旧块一", "旧块二"])
        self.index.replace_document("travel", "other", "厦门", ["保留资料"])
        self.index.replace_document("travel", "guide", "上海", ["新资料"])
        self.index.replace_document("travel", "guide", "上海", ["新资料"])
        hits = self.index.search("旅游", ["travel"], limit=10)
        self.assertEqual(sorted(hit.payload["content"] for hit in hits), sorted(["新资料", "保留资料"]))

    def test_rebuild_keeps_stable_point_ids(self):
        self.index.replace_document("travel", "guide", "上海", ["旧资料"])
        first_id = self.index.search("旅游", ["travel"])[0].id
        self.index.replace_document("travel", "guide", "上海", ["新资料"])
        self.assertEqual(self.index.search("旅游", ["travel"])[0].id, first_id)

    def test_document_deletion_is_scoped_to_knowledge(self):
        self.index.replace_document("travel-a", "guide", "上海", ["需要删除"])
        self.index.replace_document("travel-b", "guide", "上海", ["需要保留"])
        self.index.delete_document("travel-a", "guide")
        self.assertEqual(self.index.search("旅游", ["travel-a"]), [])
        self.assertEqual(self.index.search("旅游", ["travel-b"])[0].payload["content"], "需要保留")

    def test_knowledge_deletion_preserves_other_knowledge(self):
        self.index.replace_document("travel-a", "guide-a", "上海", ["需要删除"])
        self.index.replace_document("travel-b", "guide-b", "厦门", ["需要保留"])
        self.index.delete_knowledge("travel-a")
        self.index.delete_knowledge("travel-a")
        self.assertEqual(self.index.search("旅游", ["travel-a"]), [])
        self.assertEqual(self.index.search("旅游", ["travel-b"])[0].payload["content"], "需要保留")

    def test_empty_scope_and_missing_collection_are_safe(self):
        self.assertEqual(self.index.search("旅游", []), [])
        self.assertEqual(self.index.search("旅游", ["travel"]), [])
        self.index.delete_document("travel", "missing")
        self.index.delete_knowledge("travel")
        self.index.replace_document("travel", "guide", "上海", ["上海资料"])
        self.assertEqual(self.index.search("旅游", ["travel"], document_ids=[]), [])

    def test_document_allowlist_is_applied_before_top_k(self):
        self.index.replace_document("travel", "failed", "上海", ["失败文档的遗留向量"])
        self.index.replace_document("travel", "ready", "上海", ["可用资料"])
        hits = self.index.search("旅游", ["travel"], document_ids=["ready"], limit=1)
        self.assertEqual([hit.payload["content"] for hit in hits], ["可用资料"])

    def test_embedding_failure_does_not_remove_existing_vectors(self):
        self.index.replace_document("travel", "guide", "上海", ["旧资料"])
        with patch.object(self.index.embeddings, "embed_documents", side_effect=RuntimeError("embedding unavailable")):
            with self.assertRaises(RuntimeError):
                self.index.replace_document("travel", "guide", "上海", ["新资料"])
        self.assertEqual(self.index.search("旅游", ["travel"])[0].payload["content"], "旧资料")

    def test_dimension_mismatch_does_not_remove_existing_vectors(self):
        self.index.replace_document("travel", "guide", "上海", ["旧资料"])
        with patch.object(self.index.embeddings, "embed_documents", return_value=[[1.0, 0.0]]):
            with self.assertRaises(ValueError):
                self.index.replace_document("travel", "guide", "上海", ["新资料"])
        self.assertEqual(self.index.search("旅游", ["travel"])[0].payload["content"], "旧资料")

    def test_custom_embedding_service_receives_text_and_small_batches(self):
        from backend.app.rag.knowledge_index import KnowledgeIndex
        requests = []
        requested_models = []

        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            requested_models.append(payload["model"])
            texts = payload["input"] if isinstance(payload["input"], list) else [payload["input"]]
            requests.append(texts)
            return httpx.Response(200, request=request, json={
                "object": "list", "model": "custom-embedding", "usage": {"prompt_tokens": 1, "total_tokens": 1},
                "data": [{"object": "embedding", "index": index, "embedding": [1.0, 0.0, 0.0]}
                         for index, _ in enumerate(texts)]})

        with patch.object(Config, "EMBEDDING_API_KEY", "test-key"), \
                patch.object(Config, "EMBEDDING_BASE_URL", "http://embedding.test/v1"), \
                patch.object(Config, "EMBEDDING_MODEL", "legacy-embedding"), \
                patch.object(Config, "KNOWLEDGE_EMBEDDING_MODEL", "knowledge-text-embedding", create=True), \
                patch.object(httpx.Client, "send", new=send):
            index = KnowledgeIndex(client=self.client)
            index.replace_document("travel", "guide", "上海", ["上海旅游"] * 11)
            index.search("上海旅游", ["travel"])
        self.assertTrue(all(isinstance(text, str) for batch in requests for text in batch))
        self.assertTrue(all(len(batch) <= 10 for batch in requests))
        self.assertEqual(set(requested_models), {"knowledge-text-embedding"})


class FAQEmbeddingTests(unittest.TestCase):
    def test_faq_embedding_service_receives_text_for_queries_and_documents(self):
        from backend.app.rag.embeddings.embedding_generator import generate_embedding

        def send(client, request, **kwargs):
            payload = json.loads(request.content)
            texts = payload["input"] if isinstance(payload["input"], list) else [payload["input"]]
            if not all(isinstance(text, str) for text in texts):
                return httpx.Response(400, request=request, json={
                    "error": {"message": "input must be an array of strings", "type": "invalid_request_error"}})
            return httpx.Response(200, request=request, json={
                "object": "list", "model": "custom-embedding", "usage": {"prompt_tokens": 1, "total_tokens": 1},
                "data": [{"object": "embedding", "index": index, "embedding": [1.0, 0.0, 0.0]}
                         for index, _ in enumerate(texts)]})

        with patch.object(Config, "USE_LOCAL_EMBEDDINGS", False), \
                patch.object(httpx.Client, "send", new=send):
            self.assertEqual(generate_embedding("系统如何使用？"), [1.0, 0.0, 0.0])
            self.assertEqual(generate_embedding(["在哪里查看订单？", "在哪里确认审批？"]),
                             [[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
