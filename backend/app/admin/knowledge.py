import io
import logging
import uuid
import re
from pathlib import Path

from fastapi import HTTPException

from backend.app.admin.storage import audit, get_resource
from backend.app.db.database import get_connection
from backend.app.rag.knowledge_index import get_knowledge_index
from backend.app.rag.reranker import is_rerank_enabled, rerank_results

MAX_UPLOAD = 20 * 1024 * 1024
logger = logging.getLogger(__name__)
# 独立于已上传资料识别常见出行目的地，避免“新城市暂无资料”被误判为没有城市。
TRAVEL_CITIES = set("北京 天津 上海 重庆 石家庄 太原 呼和浩特 沈阳 长春 哈尔滨 南京 杭州 合肥 福州 南昌 济南 郑州 武汉 长沙 广州 南宁 海口 成都 贵阳 昆明 拉萨 西安 兰州 西宁 银川 乌鲁木齐 台北 香港 澳门 深圳 珠海 汕头 佛山 东莞 惠州 中山 江门 肇庆 湛江 苏州 无锡 常州 镇江 扬州 南通 徐州 连云港 盐城 泰州 绍兴 宁波 温州 嘉兴 湖州 金华 台州 舟山 丽水 厦门 泉州 漳州 莆田 龙岩 黄山 芜湖 安庆 洛阳 开封 南阳 青岛 烟台 威海 潍坊 淄博 大同 晋中 运城 大连 丹东 鞍山 吉林 延吉 齐齐哈尔 牡丹江 乐山 宜宾 绵阳 南充 广元 都江堰 雅安 大理 丽江 西双版纳 曲靖 玉溪 腾冲 普洱 保山 三亚 儋州 桂林 柳州 北海 梧州 玉林 阳朔 遵义 安顺 铜仁 六盘水 张家界 岳阳 衡阳 湘潭 株洲 宜昌 襄阳 黄石 荆州 九江 景德镇 上饶 赣州 萍乡 秦皇岛 唐山 保定 邯郸 张家口 承德 鄂尔多斯 包头 呼伦贝尔 赤峰 酒泉 张掖 敦煌 嘉峪关 天水 宝鸡 咸阳 延安 汉中 喀什 伊宁 吐鲁番 阿勒泰 格尔木 日喀则 林芝 昌都 阿里".split())


def document_rows(knowledge_id):
    get_resource("knowledge", knowledge_id)
    with get_connection(rows_as_dict=True) as conn:
        return conn.execute("""SELECT id,knowledge_id,name,city,file_type,parse_status,index_status,error,chunk_count,created_time,updated_time
            FROM knowledge_doc WHERE knowledge_id=%s ORDER BY updated_time DESC""", (knowledge_id,)).fetchall()


def knowledge_detail(knowledge_id):
    item = get_resource("knowledge", knowledge_id)
    with get_connection(rows_as_dict=True) as conn:
        counts = conn.execute("""SELECT count(*) AS document_count,COALESCE(sum(chunk_count),0) AS chunk_count,
            count(*) FILTER (WHERE index_status='completed') AS indexed_count,
            count(*) FILTER (WHERE parse_status='failed' OR index_status='failed') AS failed_count
            FROM knowledge_doc WHERE knowledge_id=%s""", (knowledge_id,)).fetchone()
    return {**item, **counts}


def document_detail(document_id, page=1, page_size=20):
    with get_connection(rows_as_dict=True) as conn:
        item = conn.execute("""SELECT id,knowledge_id,name,city,file_type,parse_status,index_status,error,
            chunk_count,created_time,updated_time FROM knowledge_doc WHERE id=%s""", (document_id,)).fetchone()
        if not item:
            raise HTTPException(404, "文档不存在。")
        total = conn.execute("SELECT count(*) AS count FROM knowledge_chunks WHERE document_id=%s",
                             (document_id,)).fetchone()["count"]
        chunks = conn.execute("""SELECT chunk_index,content FROM knowledge_chunks WHERE document_id=%s
            ORDER BY chunk_index LIMIT %s OFFSET %s""", (document_id, page_size, (page - 1) * page_size)).fetchall()
    return {"item": item, "chunks": chunks, "pagination": {"total": total, "page": page, "page_size": page_size}}


def parse_content(source, suffix):
    if suffix in ("md", "txt"):
        return source.decode("utf-8-sig")
    if suffix == "pdf":
        from PyPDF2 import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(source)).pages)
    if suffix == "docx":
        from docx import Document
        document = Document(io.BytesIO(source))
        return "\n".join([paragraph.text for paragraph in document.paragraphs] +
                         [" ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows])
    raise ValueError("仅支持 md、txt、pdf 和 docx。")


def _lock_document(conn, document_id):
    row = conn.execute("SELECT knowledge_id FROM knowledge_doc WHERE id=%s", (document_id,)).fetchone()
    if not row:
        raise HTTPException(404, "文档不存在。")
    # 统一先锁知识库，再锁文档，使上传、重建和删除按相同顺序执行。
    conn.execute("SELECT id FROM config_resources WHERE id=%s FOR UPDATE", (row["knowledge_id"],)).fetchone()
    row = conn.execute("SELECT * FROM knowledge_doc WHERE id=%s FOR UPDATE", (document_id,)).fetchone()
    if not row:
        raise HTTPException(404, "文档不存在。")
    return row


def index_document(document_id, actor_id, city=None):
    with get_connection(rows_as_dict=True) as conn:
        row = _lock_document(conn, document_id)
        if city is not None:
            row["city"] = city.strip()
            if not row["city"]:
                raise HTTPException(422, "请填写所属城市。")
            conn.execute("UPDATE knowledge_doc SET city=%s WHERE id=%s", (row["city"], document_id))
        conn.execute("DELETE FROM knowledge_chunks WHERE document_id=%s", (document_id,))
        try:
            content = parse_content(bytes(row["source"]), row["file_type"]).strip().replace("\x00", "")
            if not content:
                raise ValueError("未能解析到文本；扫描 PDF 需先进行 OCR。")
            if len(content) > 5_000_000:
                raise ValueError("解析文本过大，请拆分文档。")
            chunks = [content[index:index + 1000] for index in range(0, len(content), 850)]
        except Exception as error:
            logger.exception("文档解析失败：%s", document_id)
            conn.execute("""UPDATE knowledge_doc SET parse_status='failed',index_status='failed',chunk_count=0,
                error=%s,updated_time=CURRENT_TIMESTAMP WHERE id=%s""", (f"文档解析失败：{type(error).__name__}" if not isinstance(error, ValueError)
                                                                           else str(error), document_id))
            result = "failed"
        else:
            # 数据库写入不放进解析异常处理，避免事务失败后继续提交错误状态。
            with conn.cursor() as cursor:
                cursor.executemany("INSERT INTO knowledge_chunks(document_id,content,chunk_index) VALUES (%s,%s,%s)",
                                   [(document_id, chunk, index) for index, chunk in enumerate(chunks)])
            conn.execute("""UPDATE knowledge_doc SET parse_status='completed',index_status='processing',
                chunk_count=%s,error=NULL,updated_time=CURRENT_TIMESTAMP WHERE id=%s""", (len(chunks), document_id))
            try:
                get_knowledge_index().replace_document(row["knowledge_id"], document_id, row["city"], chunks)
            except Exception as error:
                logger.exception("文档向量索引失败：%s", document_id)
                message = str(error) if isinstance(error, ValueError) else f"向量索引失败（{type(error).__name__}），请检查服务配置后重试。"
                conn.execute("UPDATE knowledge_doc SET index_status='failed',error=%s WHERE id=%s", (message, document_id))
                result = "failed"
            else:
                conn.execute("UPDATE knowledge_doc SET index_status='completed' WHERE id=%s", (document_id,))
                result = "success"
        audit(conn, actor_id, "index_document", "documents", document_id, result=result)
        return conn.execute("""SELECT id,knowledge_id,name,city,file_type,parse_status,index_status,error,chunk_count,created_time,updated_time
            FROM knowledge_doc WHERE id=%s""", (document_id,)).fetchone()


def upload_document(knowledge_id, filename, source, actor_id, city):
    get_resource("knowledge", knowledge_id)
    city = city.strip()
    if not city:
        raise HTTPException(422, "请填写所属城市。")
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in ("md", "txt", "pdf", "docx"):
        raise HTTPException(400, "仅支持 md、txt、pdf 和 docx。")
    if not source or len(source) > MAX_UPLOAD:
        raise HTTPException(413, "文件不能为空，且不能超过 20 MB。")
    document_id = uuid.uuid4().hex
    with get_connection() as conn:
        conn.execute("INSERT INTO knowledge_doc(id,knowledge_id,name,city,file_type,source) VALUES (%s,%s,%s,%s,%s,%s)",
                     (document_id, knowledge_id, filename[:255], city.strip(), suffix, source))
        audit(conn, actor_id, "upload_document", "documents", document_id,
              after={"name": filename, "knowledge_id": knowledge_id, "city": city.strip()})
    return index_document(document_id, actor_id)


def rebuild_knowledge(knowledge_id, actor_id):
    items = []
    for row in document_rows(knowledge_id):
        try:
            items.append(index_document(row["id"], actor_id))
        except HTTPException as error:
            # 列表快照中的文档可能已被其他管理员删除，继续重建其余文档。
            if error.status_code != 404:
                raise
    return {"items": items, "success": all(item["index_status"] == "completed" for item in items)}


def delete_document(document_id, actor_id):
    with get_connection(rows_as_dict=True) as conn:
        row = _lock_document(conn, document_id)
        try:
            get_knowledge_index().delete_document(row["knowledge_id"], document_id)
        except Exception as error:
            logger.exception("删除文档向量失败：%s", document_id)
            raise HTTPException(503, "向量索引删除失败，文档已保留，请稍后重试。") from error
        conn.execute("DELETE FROM knowledge_doc WHERE id=%s", (document_id,))
        audit(conn, actor_id, "delete_document", "documents", document_id)


def delete_knowledge_index(knowledge_id):
    try:
        get_knowledge_index().delete_knowledge(knowledge_id)
    except Exception as error:
        logger.exception("删除知识库向量失败：%s", knowledge_id)
        raise HTTPException(503, "向量索引删除失败，知识库已保留，请稍后重试。") from error


def available_knowledge_cities():
    """读取已启用且完成索引的文档城市元数据。"""
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("""SELECT DISTINCT btrim(d.city) AS city
            FROM knowledge_doc d JOIN config_resources k ON k.id=d.knowledge_id
            WHERE k.resource_type='knowledge' AND k.data->>'status'='active'
              AND d.index_status='completed' AND btrim(d.city)<>''
            ORDER BY city""").fetchall()
    return [row["city"] for row in rows]


def search_chunks(knowledge_ids, query, top_k=5, city=None, *, previous_queries=()):
    if knowledge_ids is not None and not knowledge_ids:
        return []
    with get_connection(rows_as_dict=True) as conn:
        documents = conn.execute("""SELECT d.id,d.knowledge_id,d.city,d.index_status,k.data->>'status' AS knowledge_status
            FROM knowledge_doc d
            JOIN config_resources k ON k.id=d.knowledge_id
            WHERE k.resource_type='knowledge'
            AND (%s::text[] IS NULL OR d.knowledge_id=ANY(%s::text[]))""", (knowledge_ids, knowledge_ids)).fetchall()
    city = city.strip() if city else ""
    # 先从当前问题及最近的用户问题识别城市，再判断资料可用性，避免目标城市不可用时串城。
    cities = [city] if city else []
    if not cities:
        for text in (query, *previous_queries):
            cities = list(dict.fromkeys(row["city"] for row in documents if row["city"] and
                          (row["city"] in text or (row["city"].endswith("市") and row["city"][:-1] in text))))
            # 即使新目的地没有资料，也不能回退到更早的城市。直辖市及明确目的地表达独立识别。
            destinations = [name for name in TRAVEL_CITIES if name in text]
            destinations.extend(re.findall(r"(?:改去|改到|换到|换去|前往|去|到)([\u4e00-\u9fff]{2,12}?)(?:旅游|旅行|出差|游玩|[，。？！\s]|$)", text))
            destinations.extend(re.findall(r"([\u4e00-\u9fff]{2,8}市)", text))
            if not cities and destinations:
                return []
            if cities:
                break
    # 智能体共享检索必须先确定城市；管理端指定知识库的检索仍可检查未标注城市的资料。
    if knowledge_ids is None and not cities:
        return []
    documents = [row for row in documents if row["knowledge_status"] == "active" and row["index_status"] == "completed"
                 and (not cities or row["city"] in cities)]
    if not documents:
        return []
    allowed_ids = list(dict.fromkeys(row["knowledge_id"] for row in documents))
    document_ids = [row["id"] for row in documents]
    try:
        candidate_limit = max(top_k * 4, 20) if is_rerank_enabled() else top_k
        hits = get_knowledge_index().search(query, allowed_ids, cities=cities, document_ids=document_ids, limit=candidate_limit)
    except Exception as error:
        logger.exception("知识库向量检索失败")
        raise HTTPException(503, "知识库向量检索暂时不可用，请稍后重试。") from error
    if not hits:
        return []
    hit_keys = [(hit.payload.get("document_id"), hit.payload.get("chunk_index")) for hit in hits if hit.payload and
                isinstance(hit.payload.get("document_id"), str) and isinstance(hit.payload.get("chunk_index"), int)]
    if not hit_keys:
        return []
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("""SELECT c.content,c.chunk_index,d.name AS document_name,d.id AS document_id,d.knowledge_id,d.city
            FROM knowledge_chunks c JOIN knowledge_doc d ON d.id=c.document_id
            JOIN unnest(%s::text[],%s::integer[]) AS h(document_id,chunk_index)
                ON h.document_id=c.document_id AND h.chunk_index=c.chunk_index
            JOIN config_resources k ON k.id=d.knowledge_id
            WHERE d.id=ANY(%s) AND d.knowledge_id=ANY(%s) AND k.resource_type='knowledge'
            AND k.data->>'status'='active' AND d.index_status='completed'""",
            ([key[0] for key in hit_keys], [key[1] for key in hit_keys], document_ids, allowed_ids)).fetchall()
    chunks = {(row["document_id"], row["chunk_index"]): row for row in rows}
    results = []
    for hit in hits:
        payload = hit.payload or {}
        row = chunks.get((payload.get("document_id"), payload.get("chunk_index")))
        # 返回数据库中的现行名称及正文，丢弃未提交、已删除或重建前的旧向量。
        if row and row["knowledge_id"] == payload.get("knowledge_id") and row["city"] == payload.get("city") \
                and row["content"] == payload.get("content") and (not cities or row["city"] in cities):
            results.append({**row, "score": round(float(hit.score), 4)})
    return rerank_results(query, results, limit=top_k)
