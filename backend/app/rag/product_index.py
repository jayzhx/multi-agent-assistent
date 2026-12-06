import json
import uuid
from functools import lru_cache

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from backend.app.core.settings import get_settings
from backend.app.rag.vectordb.chunkenizer import recursive_character_splitting

PRODUCT_COLLECTIONS = {"flight": "flights_collection", "hotel": "hotels_collection", "car": "car_rentals_collection"}


class ProductIndex:
    """按产品 ID 增量同步已启用产品，不重建或清空整个集合。"""

    def __init__(self, client=None, embeddings=None):
        settings = get_settings()
        self.client = client if client is not None else QdrantClient(
            url=settings.QDRANT_URL, api_key=settings.QDRANT_KEY or None, timeout=60)
        self.embeddings = embeddings

    def _ensure_collection(self, name, dimensions):
        if not self.client.collection_exists(name):
            try:
                self.client.create_collection(name, vectors_config=models.VectorParams(size=dimensions, distance=models.Distance.COSINE))
            except UnexpectedResponse as error:
                if error.status_code != 409:
                    raise
        collection = self.client.get_collection(name)
        vectors = collection.config.params.vectors
        if not isinstance(vectors, models.VectorParams) or vectors.size != dimensions:
            raise ValueError(f"产品集合 {name} 的向量维度与当前模型不一致，请检查模型配置。")
        if "product_id" not in collection.payload_schema:
            self.client.create_payload_index(name, field_name="product_id", field_schema=models.PayloadSchemaType.INTEGER, wait=True)

    def sync_products(self, products):
        chunks = []
        metadata = []
        for product in products:
            if not product["active"]:
                continue
            text = json.dumps({key: value for key, value in product.items() if key != "active"}, ensure_ascii=False, default=str)
            for index, chunk in enumerate(recursive_character_splitting(text, chunk_size=1800, chunk_overlap=100)):
                chunks.append(chunk)
                metadata.append((product, index, chunk))
        vectors = []
        for offset in range(0, len(chunks), 10):
            batch = chunks[offset:offset + 10]
            if self.embeddings is not None:
                vectors.extend(self.embeddings.embed_documents(batch))
            else:
                from backend.app.rag.embeddings.embedding_generator import generate_embedding
                vectors.extend(generate_embedding(batch))
        if len(vectors) != len(chunks) or (vectors and (not vectors[0] or any(len(vector) != len(vectors[0]) for vector in vectors))):
            raise ValueError("产品向量数量或维度不正确。")
        # 全部向量生成并校验完成后才更新索引，避免模型失败时破坏旧索引。
        points = {kind: [] for kind in PRODUCT_COLLECTIONS}
        for (product, index, chunk), vector in zip(metadata, vectors):
            kind = product["product_type"]
            points[kind].append(models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"product:{kind}:{product['id']}:{index}")), vector=vector,
                payload={"product_id": product["id"], "product_code": product["product_code"], "product_type": kind,
                         "content": chunk, "chunk_index": index}))
        for kind, entries in points.items():
            if entries:
                self._ensure_collection(PRODUCT_COLLECTIONS[kind], len(vectors[0]))
        for kind, name in PRODUCT_COLLECTIONS.items():
            product_ids = [product["id"] for product in products if product["product_type"] == kind]
            if not product_ids or not self.client.collection_exists(name):
                continue
            entries = points[kind]
            for offset in range(0, len(entries), 64):
                self.client.upsert(name, points=entries[offset:offset + 64], wait=True)
            # 先写入稳定点 ID，再移除该批产品的旧分块及停用产品，兼容旧版随机点 ID。
            self.client.delete(name, points_selector=models.FilterSelector(filter=models.Filter(
                must=[models.FieldCondition(key="product_id", match=models.MatchAny(any=product_ids))],
                must_not=[models.HasIdCondition(has_id=[point.id for point in entries])] if entries else None)), wait=True)
        return {"indexed": sum(bool(product["active"]) for product in products),
                "removed": sum(not product["active"] for product in products)}


@lru_cache(maxsize=1)
def get_product_index():
    return ProductIndex()
