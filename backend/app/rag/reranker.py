import logging
import math

import httpx

from backend.app.core.settings import get_settings

logger = logging.getLogger(__name__)


def is_rerank_enabled():
    settings = get_settings()
    return bool(settings.RERANK_API_KEY and settings.RERANK_BASE_URL and settings.RERANK_MODEL)


def rerank_results(query, items, *, limit=5, text_key="content"):
    """对已校验的候选重排序，服务不可用时保留原顺序与分数。"""
    if limit <= 0:
        return []
    fallback = items[:limit]
    if len(items) < 2 or not is_rerank_enabled():
        return fallback
    settings = get_settings()
    base_url = settings.RERANK_BASE_URL.rstrip("/")
    # 千问重排序使用独立兼容路径，允许复用对话模型格式的基础地址。
    if base_url.endswith("/compatible-mode/v1"):
        base_url = base_url.removesuffix("/compatible-mode/v1") + "/compatible-api/v1"
    try:
        with httpx.Client(timeout=10) as client:
            response = client.post(
                f"{base_url}/reranks", headers={"Authorization": f"Bearer {settings.RERANK_API_KEY}"},
                json={"model": settings.RERANK_MODEL, "query": query,
                      "documents": [item[text_key] for item in items], "top_n": len(fallback)})
            response.raise_for_status()
            results = response.json()["results"]
        if not isinstance(results, list) or len(results) < len(fallback):
            raise ValueError("重排序结果数量不足")
        ranked = []
        seen = set()
        for result in results:
            index = result["index"]
            score = result["relevance_score"]
            if type(index) is not int or not 0 <= index < len(items) or index in seen \
                    or type(score) not in (int, float) or not math.isfinite(score):
                raise ValueError("重排序结果索引或分数无效")
            seen.add(index)
            ranked.append({**items[index], "rerank_score": float(score)})
        return sorted(ranked, key=lambda item: item["rerank_score"], reverse=True)[:limit]
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        # 不记录响应正文、请求内容或凭据，重排序失败不阻断知识检索。
        logger.warning("重排序失败，保留原检索排序（%s）", type(error).__name__)
        return fallback
