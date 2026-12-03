import importlib.util

from qdrant_client import QdrantClient


class FixedEmbeddings:
    # 使用相同向量，让隔离测试只能依赖真实的元数据过滤。
    def embed_documents(self, texts):
        return [[1.0, 0.0, 0.0] for _ in texts]

    def embed_query(self, text):
        return [1.0, 0.0, 0.0]


def create_test_index(client=None, embeddings=None):
    if importlib.util.find_spec("backend.app.rag.knowledge_index") is None:
        raise AssertionError("管理端文档尚未接入 Qdrant 知识索引。")
    from backend.app.rag.knowledge_index import KnowledgeIndex
    return KnowledgeIndex(client=client if client is not None else QdrantClient(":memory:"),
                          embeddings=embeddings if embeddings is not None else FixedEmbeddings())
