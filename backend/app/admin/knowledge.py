import io
import math
import re
import uuid
from pathlib import Path

from fastapi import HTTPException

from backend.app.admin.storage import audit, get_resource
from backend.app.db.database import get_connection

MAX_UPLOAD = 20 * 1024 * 1024


def document_rows(knowledge_id):
    get_resource("knowledge", knowledge_id)
    with get_connection(rows_as_dict=True) as conn:
        return conn.execute("""SELECT id,knowledge_id,name,file_type,parse_status,index_status,error,chunk_count,updated_at
            FROM admin_documents WHERE knowledge_id=%s ORDER BY updated_at DESC""", (knowledge_id,)).fetchall()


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


def index_document(document_id, actor_id):
    with get_connection(rows_as_dict=True) as conn:
        row = conn.execute("SELECT * FROM admin_documents WHERE id=%s FOR UPDATE", (document_id,)).fetchone()
        if not row:
            raise HTTPException(404, "文档不存在。")
        conn.execute("DELETE FROM admin_chunks WHERE document_id=%s", (document_id,))
        try:
            content = parse_content(bytes(row["source"]), row["file_type"]).strip().replace("\x00", "")
            if not content:
                raise ValueError("未能解析到文本；扫描 PDF 需先进行 OCR。")
            if len(content) > 5_000_000:
                raise ValueError("解析文本过大，请拆分文档。")
            chunks = [content[index:index + 1000] for index in range(0, len(content), 850)]
            with conn.cursor() as cursor:
                cursor.executemany("INSERT INTO admin_chunks(document_id,content,chunk_index) VALUES (%s,%s,%s)",
                                   [(document_id, chunk, index) for index, chunk in enumerate(chunks)])
            conn.execute("""UPDATE admin_documents SET parse_status='completed',index_status='completed',
                chunk_count=%s,error=NULL,updated_at=CURRENT_TIMESTAMP WHERE id=%s""", (len(chunks), document_id))
            result = "success"
        except Exception as error:
            # 解析错误持久化，允许管理员修正文档后重试；数据库错误仍由事务处理。
            conn.execute("""UPDATE admin_documents SET parse_status='failed',index_status='failed',chunk_count=0,
                error=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s""", (f"文档解析失败：{type(error).__name__}" if not isinstance(error, ValueError)
                                                                           else str(error), document_id))
            result = "failed"
        audit(conn, actor_id, "index_document", "documents", document_id, result=result)
        return conn.execute("""SELECT id,knowledge_id,name,file_type,parse_status,index_status,error,chunk_count,updated_at
            FROM admin_documents WHERE id=%s""", (document_id,)).fetchone()


def upload_document(knowledge_id, filename, source, actor_id):
    get_resource("knowledge", knowledge_id)
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in ("md", "txt", "pdf", "docx"):
        raise HTTPException(400, "仅支持 md、txt、pdf 和 docx。")
    if not source or len(source) > MAX_UPLOAD:
        raise HTTPException(413, "文件不能为空，且不能超过 20 MB。")
    document_id = uuid.uuid4().hex
    with get_connection() as conn:
        conn.execute("INSERT INTO admin_documents(id,knowledge_id,name,file_type,source) VALUES (%s,%s,%s,%s,%s)",
                     (document_id, knowledge_id, filename[:255], suffix, source))
        audit(conn, actor_id, "upload_document", "documents", document_id, after={"name": filename, "knowledge_id": knowledge_id})
    return index_document(document_id, actor_id)


def search_chunks(knowledge_ids, query, top_k=5):
    if not knowledge_ids:
        return []
    # 中文采用双字词，英文采用完整词；全文索引用于英文，子串匹配兼容中文。
    terms = re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", query.lower())
    tokens = list(dict.fromkeys(token for term in terms for token in
                  ([term] if len(term) < 3 or term.isascii() else [term] + [term[index:index + 2] for index in range(len(term) - 1)])))[:100]
    if not tokens:
        return []
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("""SELECT c.content,c.chunk_index,d.name AS document_name,d.id AS document_id,d.knowledge_id,
            (SELECT sum((length(lower(c.content))-length(replace(lower(c.content),term,'')))::float / greatest(length(term),1))
             FROM unnest(%s::text[]) term) AS score
            FROM admin_chunks c JOIN admin_documents d ON d.id=c.document_id
            JOIN admin_resources k ON k.id=d.knowledge_id
            WHERE d.knowledge_id=ANY(%s) AND k.data->>'status'='active' AND d.index_status='completed'
            AND (lower(c.content) LIKE ANY(%s) OR to_tsvector('simple', c.content) @@ plainto_tsquery('simple', %s))
            ORDER BY score DESC,d.id,c.chunk_index LIMIT %s""",
            (tokens, knowledge_ids, [f"%{token}%" for token in tokens], query, top_k)).fetchall()
    for row in rows:
        row["score"] = round(1 - math.exp(-float(row["score"] or 0) / 5), 4)
    return rows
