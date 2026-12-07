"""用一张 PostgreSQL 表管理图状态及节点写入。"""

import asyncio
import atexit
import base64
from contextlib import contextmanager
from pathlib import Path
import random
import threading
import zlib

from langgraph.checkpoint.base import (
    WRITES_IDX_MAP, BaseCheckpointSaver, CheckpointTuple, get_checkpoint_id,
    get_serializable_checkpoint_metadata,
)
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from backend.app.core.settings import get_settings


CHECKPOINT_TABLES = {"graph_checkpoints"}
LEGACY_CHECKPOINT_TABLES = {"checkpoint_migrations", "checkpoints", "checkpoint_blobs", "checkpoint_writes"}
_pools = {}
_pool_lock = threading.Lock()


def setup_checkpoint_table(conn):
    """初始化单表结构，事务和锁由调用方管理。"""
    schema_path = Path(__file__).resolve().parents[1] / "migrations" / "graph_checkpoints.sql"
    conn.execute(schema_path.read_text(encoding="utf-8"), prepare=False)


def _connection_pool():
    settings = get_settings()
    connection_info = make_conninfo(
        host=settings.DATABASE_HOST, port=settings.DATABASE_PORT, dbname=settings.DATABASE_NAME,
        user=settings.DATABASE_USER, password=settings.DATABASE_PASSWORD,
        options=f"-c search_path={settings.DATABASE_SCHEMA},public",
    )
    with _pool_lock:
        if connection_info not in _pools:
            pool = ConnectionPool(connection_info, min_size=1, max_size=5,
                                  kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0})
            try:
                with pool.connection() as conn, conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(hashtext('travel:checkpoint-setup'))")
                    legacy = conn.execute("""SELECT tablename FROM pg_tables
                        WHERE schemaname=current_schema() AND tablename=ANY(%s)""",
                        (sorted(LEGACY_CHECKPOINT_TABLES),)).fetchall()
                    if legacy:
                        raise RuntimeError("发现旧检查点表，请先运行 python -m backend.app.scripts.migrate_checkpoints。")
                    setup_checkpoint_table(conn)
            except Exception:
                pool.close()
                raise
            _pools[connection_info] = pool
        return _pools[connection_info]


def checkpoint_saver():
    _connection_pool()
    return PostgresCheckpointer()


def close_checkpointers():
    """在进程退出或测试数据库清理前释放全部连接。"""
    with _pool_lock:
        for pool in _pools.values():
            pool.close()
        _pools.clear()


class PostgresCheckpointer(BaseCheckpointSaver):
    """保存完整快照，用事务行锁合并同一检查点的节点写入。"""

    def __init__(self, *, conn=None, serde=None):
        super().__init__(serde=serde)
        self.conn = conn

    @contextmanager
    def _connection(self):
        if self.conn is not None:
            yield self.conn
        else:
            with _connection_pool().connection() as conn:
                yield conn

    def get_next_version(self, current, channel):
        version = int(str(current).split(".")[0]) if current is not None else 0
        return f"{version + 1:032}.{random.random():016}"

    def _load_row(self, row):
        if row["format_version"] != 1:
            raise ValueError("不支持的检查点存储格式版本。")
        config = {"configurable": {key: row[key] for key in ("thread_id", "checkpoint_ns", "checkpoint_id")}}
        checkpoint_type = row["checkpoint_type"]
        checkpoint_data = bytes(row["checkpoint_data"])
        # 按记录标记解压，原有未压缩检查点继续使用原序列化格式。
        if checkpoint_type.startswith("zlib:"):
            checkpoint_type = checkpoint_type.removeprefix("zlib:")
            checkpoint_data = zlib.decompress(checkpoint_data)
        checkpoint = self.serde.loads_typed((checkpoint_type, checkpoint_data))
        parent = ({"configurable": {**config["configurable"], "checkpoint_id": row["parent_checkpoint_id"]}}
                  if row["parent_checkpoint_id"] else None)
        writes = [(task_id, item["channel"], self.serde.loads_typed((item["type"], base64.b64decode(item["data"]))))
                  for task_id, items in sorted(row["pending_writes"].items())
                  for _, item in sorted(items.items(), key=lambda pair: int(pair[0]))]
        return CheckpointTuple(config, checkpoint, row["metadata"], parent, writes)

    def get_tuple(self, config):
        configurable = config["configurable"]
        query = "SELECT * FROM graph_checkpoints WHERE thread_id=%s AND checkpoint_ns=%s AND checkpoint_data IS NOT NULL"
        args = [configurable["thread_id"], configurable.get("checkpoint_ns", "")]
        if checkpoint_id := get_checkpoint_id(config):
            query += " AND checkpoint_id=%s"
            args.append(checkpoint_id)
        query += " ORDER BY checkpoint_id DESC LIMIT 1"
        with self._connection() as conn:
            row = conn.execute(query, args).fetchone()
        return self._load_row(row) if row else None

    def list(self, config, *, filter=None, before=None, limit=None):
        if limit is not None and limit <= 0:
            return
        conditions = ["checkpoint_data IS NOT NULL"]
        args = []
        if config:
            configurable = config["configurable"]
            conditions.append("thread_id=%s")
            args.append(configurable["thread_id"])
            for key in ("checkpoint_ns", "checkpoint_id"):
                if key in configurable:
                    conditions.append(f"{key}=%s")
                    args.append(configurable[key])
        if filter:
            conditions.append("metadata @> %s")
            args.append(Jsonb(filter))
        if before and get_checkpoint_id(before):
            conditions.append("checkpoint_id < %s")
            args.append(get_checkpoint_id(before))
        query = "SELECT * FROM graph_checkpoints WHERE " + " AND ".join(conditions) + " ORDER BY checkpoint_id DESC"
        if limit is not None:
            query += " LIMIT %s"
            args.append(limit)
        with self._connection() as conn:
            rows = conn.execute(query, args).fetchall()
        for row in rows:
            yield self._load_row(row)

    def put(self, config, checkpoint, metadata, new_versions):
        configurable = config["configurable"]
        checkpoint_type, checkpoint_data = self.serde.dumps_typed(checkpoint)
        # 大快照仅在压缩后更小时替换，减少每个节点完整状态的传输开销。
        if len(checkpoint_data) >= 4096:
            compressed_data = zlib.compress(checkpoint_data)
            if len(compressed_data) < len(checkpoint_data):
                checkpoint_type = "zlib:" + checkpoint_type
                checkpoint_data = compressed_data
        args = (configurable["thread_id"], configurable.get("checkpoint_ns", ""), checkpoint["id"],
                configurable.get("checkpoint_id"), checkpoint_type, checkpoint_data,
                Jsonb(get_serializable_checkpoint_metadata(config, metadata)))
        with self._connection() as conn:
            conn.execute("""INSERT INTO graph_checkpoints
                (thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id, checkpoint_type, checkpoint_data, metadata)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id) DO UPDATE SET
                parent_checkpoint_id=EXCLUDED.parent_checkpoint_id, checkpoint_type=EXCLUDED.checkpoint_type,
                checkpoint_data=EXCLUDED.checkpoint_data, metadata=EXCLUDED.metadata, updated_time=now()""", args)
        return {"configurable": {"thread_id": args[0], "checkpoint_ns": args[1], "checkpoint_id": checkpoint["id"]}}

    def put_writes(self, config, writes, task_id, task_path=""):
        if not writes:
            return
        configurable = config["configurable"]
        key = (configurable["thread_id"], configurable.get("checkpoint_ns", ""), configurable["checkpoint_id"])
        encoded = []
        for index, (channel, value) in enumerate(writes):
            value_type, data = self.serde.dumps_typed(value)
            encoded.append((str(WRITES_IDX_MAP.get(channel, index)), {
                "channel": channel, "type": value_type, "data": base64.b64encode(data).decode("ascii"),
                "task_path": task_path,
            }))
        with self._connection() as conn, conn.transaction():
            conn.execute("""INSERT INTO graph_checkpoints (thread_id,checkpoint_ns,checkpoint_id)
                VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""", key)
            row = conn.execute("""SELECT pending_writes FROM graph_checkpoints
                WHERE thread_id=%s AND checkpoint_ns=%s AND checkpoint_id=%s FOR UPDATE""", key).fetchone()
            pending = row["pending_writes"]
            task = pending.setdefault(task_id, {})
            for index, item in encoded:
                if int(index) < 0 or index not in task:
                    task[index] = item
            conn.execute("""UPDATE graph_checkpoints SET pending_writes=%s,updated_time=now()
                WHERE thread_id=%s AND checkpoint_ns=%s AND checkpoint_id=%s""", (Jsonb(pending), *key))

    def delete_thread(self, thread_id):
        with self._connection() as conn:
            conn.execute("DELETE FROM graph_checkpoints WHERE thread_id=%s", (thread_id,))

    async def aget_tuple(self, config):
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        rows = await asyncio.to_thread(lambda: list(self.list(config, filter=filter, before=before, limit=limit)))
        for row in rows:
            yield row

    async def aput(self, config, checkpoint, metadata, new_versions):
        return await asyncio.to_thread(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        return await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id):
        return await asyncio.to_thread(self.delete_thread, thread_id)


atexit.register(close_checkpointers)
