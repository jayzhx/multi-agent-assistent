import importlib
import importlib.util
import unittest
import uuid
import warnings
from unittest.mock import patch

from qdrant_client import QdrantClient, models

from backend.app.tests.knowledge_support import FixedEmbeddings


class ProductVectorTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("backend.app.rag.product_index"), "尚未实现产品增量向量索引")
        module = importlib.import_module("backend.app.rag.product_index")
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="Payload indexes have no effect in the local Qdrant.*")
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.index = module.ProductIndex(client=self.client, embeddings=FixedEmbeddings())
        self.hotel = {"id": 21, "product_code": "HOTEL-21", "product_type": "hotel", "active": True,
                      "name": "深圳龙华测试酒店", "location": "深圳市龙华区", "room_type": "大床房",
                      "price": 188, "attributes": {"description": "适合亲子入住"}}

    def points(self, collection="hotels_collection"):
        return self.client.scroll(collection, limit=100, with_payload=True)[0]

    def test_enabled_products_create_separate_collections_with_product_ids(self):
        flight = {**self.hotel, "id": 22, "product_type": "flight", "name": "深圳航班", "flight_no": "CZ1234"}
        car = {**self.hotel, "id": 23, "product_type": "car", "name": "深圳租车", "vehicle_class": "SUV"}
        result = self.index.sync_products([self.hotel, flight, car])
        self.assertEqual(result, {"indexed": 3, "removed": 0})
        for collection, product_id in (("hotels_collection", 21), ("flights_collection", 22), ("car_rentals_collection", 23)):
            points = self.points(collection)
            self.assertEqual([point.payload["product_id"] for point in points], [product_id])
            self.assertIn("深圳", points[0].payload["content"])
        self.assertIn("亲子入住", self.points()[0].payload["content"])

    def test_reimport_preserves_point_ids_and_does_not_duplicate(self):
        self.index.sync_products([self.hotel])
        first_id = self.points()[0].id
        self.index.sync_products([{**self.hotel, "name": "深圳龙华更新酒店"}])
        points = self.points()
        self.assertEqual([point.id for point in points], [first_id])
        self.assertIn("更新酒店", points[0].payload["content"])

    def test_replacement_removes_old_chunks_and_preserves_other_products(self):
        self.index.sync_products([{**self.hotel, "attributes": {"description": "亲子介绍" * 1300}},
                                  {**self.hotel, "id": 99, "name": "保留酒店"}])
        self.assertGreater(len(self.points()), 2)
        self.index.sync_products([self.hotel])
        self.assertEqual(sorted(point.payload["product_id"] for point in self.points()), [21, 99])

    def test_disabling_product_removes_legacy_and_current_vectors_only(self):
        self.index.sync_products([self.hotel, {**self.hotel, "id": 99}])
        self.client.upsert("hotels_collection", points=[models.PointStruct(
            id=str(uuid.uuid4()), vector=[1.0, 0.0, 0.0], payload={"product_id": 21, "content": "旧索引"})])
        result = self.index.sync_products([{**self.hotel, "active": False}])
        self.assertEqual(result, {"indexed": 0, "removed": 1})
        self.assertEqual([point.payload["product_id"] for point in self.points()], [99])

    def test_disabled_products_do_not_call_embeddings_or_create_collections(self):
        with patch.object(self.index.embeddings, "embed_documents", side_effect=AssertionError("不能向量化停用产品")):
            self.index.sync_products([{**self.hotel, "active": False}])
        self.assertEqual(self.client.get_collections().collections, [])

    def test_embedding_failure_preserves_existing_vectors(self):
        self.index.sync_products([self.hotel])
        with patch.object(self.index.embeddings, "embed_documents", side_effect=RuntimeError("unavailable")):
            with self.assertRaises(RuntimeError):
                self.index.sync_products([{**self.hotel, "name": "不能写入的新名称"}])
        self.assertIn("深圳龙华测试酒店", self.points()[0].payload["content"])

    def test_dimension_mismatch_does_not_recreate_collection(self):
        self.index.sync_products([self.hotel])
        with patch.object(self.index.embeddings, "embed_documents", return_value=[[1.0, 0.0]]):
            with self.assertRaises(ValueError):
                self.index.sync_products([{**self.hotel, "name": "维度错误"}])
        self.assertIn("深圳龙华测试酒店", self.points()[0].payload["content"])

    def test_embedding_batches_have_bounded_text_and_size(self):
        batches = []
        def embed(texts):
            batches.append(texts)
            return [[1.0, 0.0, 0.0] for _ in texts]
        with patch.object(self.index.embeddings, "embed_documents", side_effect=embed):
            self.index.sync_products([{**self.hotel, "id": index} for index in range(25)])
        self.assertEqual([len(batch) for batch in batches], [10, 10, 5])
        self.assertTrue(all(isinstance(text, str) and len(text) <= 1800 for batch in batches for text in batch))


def create_test_product_index():
    from backend.app.rag.product_index import ProductIndex
    return ProductIndex(client=QdrantClient(":memory:"), embeddings=FixedEmbeddings())
