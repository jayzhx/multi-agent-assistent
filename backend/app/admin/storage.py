import base64
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi import HTTPException
from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


def initialize_schema():
    migration_dir = Path(__file__).parents[1] / "migrations"
    with get_connection() as conn:
        conn.execute((migration_dir / "init_postgresql.sql").read_text(encoding="utf-8"), prepare=False)
        # 已有表不会被建表语句更新，启动时还需同步产品类型及订单报价字段。
        conn.execute((migration_dir / "003_meituan_travel.sql").read_text(encoding="utf-8"), prepare=False)


def cipher():
    # 独立密钥优先，未配置时复用应用签名密钥派生加密密钥。
    secret = os.environ.get("ADMIN_ENCRYPTION_KEY") or os.environ.get("WEB_APP_SECRET_KEY", "dev-web-app-secret")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def redact(value):
    if isinstance(value, dict):
        return {key: "***" if re.search(r"secret|password|credential|token|api_key|authorization", key, re.I)
                and item else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def get_resource(resource_type, resource_id, *, private=False, conn=None):
    if conn is None:
        with get_connection(rows_as_dict=True) as connection:
            return get_resource(resource_type, resource_id, private=private, conn=connection)
    row = conn.execute("SELECT * FROM config_resources WHERE resource_type = %s AND id = %s",
                       (resource_type, resource_id)).fetchone()
    if not row:
        raise HTTPException(404, "管理对象不存在。")
    data = dict(row["data"])
    credentials = json.loads(cipher().decrypt(row["credentials"].encode())) if row["credentials"] else {}
    if private:
        data.update(credentials)
    else:
        # 参数定义中的 api_key、max_tokens 等名称属于 Schema，不是实际凭据。
        input_schema = data.pop("input_schema", None) if resource_type == "tools" else None
        data = redact(data)
        if input_schema is not None:
            data["input_schema"] = input_schema
        for key, value in credentials.items():
            if key == "config":
                data[key] = redact(value)
            else:
                data[f"{key}_configured"] = bool(value)
    return {**data, "id": row["id"], "created_time": row["created_time"], "updated_time": row["updated_time"]}


def resource_list(resource_type):
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("SELECT id FROM config_resources WHERE resource_type = %s ORDER BY created_time, id",
                            (resource_type,)).fetchall()
        return [get_resource(resource_type, row["id"], conn=conn) for row in rows]


def audit(conn, actor_id, action, target_type, target_id, *, before=None, after=None,
          category="configuration", result="success", details=None, summary=""):
    details = {**(details or {}), "category": category, "before_data": before, "after_data": after}
    conn.execute("""INSERT INTO operation_log
        (actor_id,session_id,log_type,title,content,action,target_type,target_id,result,details,request_id)
        VALUES (%s,%s,'audit',%s,%s,%s,%s,%s,%s,%s,%s)""",
        (actor_id, details.get("session_id"), (summary or action)[:200], summary, action, target_type, str(target_id), result,
         Jsonb(redact(json.loads(json.dumps(details, default=str)))), uuid.uuid4().hex))


def save_resource(resource_type, data, actor_id=None, resource_id=None, *, seed=False):
    resource_id = resource_id or data.get("id") or uuid.uuid4().hex
    with get_connection(rows_as_dict=True) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{resource_type}:{resource_id}",))
        existing = conn.execute("SELECT resource_type FROM config_resources WHERE id = %s", (resource_id,)).fetchone()
        if seed and existing:
            return get_resource(resource_type, resource_id, conn=conn)
        if existing and existing["resource_type"] != resource_type:
            raise HTTPException(409, "对象 ID 已存在。")
        before = get_resource(resource_type, resource_id, private=True, conn=conn) if existing else {}
        merged = {**before, **data}
        for key in ("id", "created_time", "updated_time"):
            merged.pop(key, None)
        credentials = {}
        if "config" in merged:
            def restore(value, previous):
                if isinstance(value, dict):
                    return {key: restore(item, previous.get(key) if isinstance(previous, dict) else None) for key, item in value.items()}
                return previous if value == "***" and previous is not None else value
            credentials["config"] = restore(merged.pop("config"), before.get("config", {}))
        for key in ("api_key", "app_secret", "credential", "secret"):
            value = merged.pop(key, None)
            # 空密钥表示保留原值，避免编辑普通字段时覆盖凭据。
            if not value:
                value = before.get(key)
            if value:
                credentials[key] = value
        encrypted = cipher().encrypt(json.dumps(credentials).encode()).decode() if credentials else ""
        conn.execute("""INSERT INTO config_resources(id,resource_type,data,credentials) VALUES (%s,%s,%s,%s)
            ON CONFLICT(id) DO UPDATE SET data=EXCLUDED.data,credentials=EXCLUDED.credentials,updated_time=CURRENT_TIMESTAMP""",
                     (resource_id, resource_type, Jsonb(merged), encrypted))
        after = get_resource(resource_type, resource_id, conn=conn)
        if not seed:
            audit(conn, actor_id, "update" if existing else "create", resource_type, resource_id, before=before, after=after)
        return after


def paginate(items, page=1, page_size=20):
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "pagination": {"total": len(items), "page": page, "page_size": page_size}}
