"""将官方四表检查点迁移为单表，校验成功后在同一事务内删除旧表。"""

import argparse
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess

from langgraph.checkpoint.serde.types import TASKS
from psycopg import sql
from psycopg.types.json import Jsonb

from backend.app.core.settings import get_settings
from backend.app.db.checkpoints import (
    LEGACY_CHECKPOINT_TABLES, PostgresCheckpointer, close_checkpointers, setup_checkpoint_table,
)
from backend.app.db.database import get_connection


def migrate_checkpoints(conn):
    """调用前停止图写入进程；任何转换或校验失败都会回滚，包括删表。"""
    with conn.transaction():
        conn.execute("SET LOCAL lock_timeout='10s'")
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('travel:checkpoint-setup'))")
        tables = {row["tablename"] for row in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()")}
        legacy = tables & LEGACY_CHECKPOINT_TABLES
        if legacy and legacy != LEGACY_CHECKPOINT_TABLES:
            raise ValueError("旧检查点表不完整，停止迁移并保留现有数据。")
        setup_checkpoint_table(conn)
        if not legacy:
            return {"checkpoints": 0, "writes": 0, "removed_tables": []}
        conn.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
            sql.SQL(", ").join(sql.Identifier(table) for table in sorted(legacy | {"graph_checkpoints"}))
        ))
        if conn.execute("SELECT 1 FROM graph_checkpoints LIMIT 1").fetchone():
            raise ValueError("目标检查点表非空，停止迁移，不能覆盖已有图状态。")

        saver = PostgresCheckpointer(conn=conn)
        checkpoints = conn.execute("SELECT * FROM checkpoints ORDER BY checkpoint_id").fetchall()
        blobs = {(row["thread_id"], row["checkpoint_ns"], row["channel"], row["version"]): row
                 for row in conn.execute("SELECT * FROM checkpoint_blobs")}
        writes = conn.execute("SELECT * FROM checkpoint_writes ORDER BY task_path,task_id,idx").fetchall()
        expected_writes = {}
        for row in writes:
            key = (row["thread_id"], row["checkpoint_ns"], row["checkpoint_id"])
            expected_writes.setdefault(key, {}).setdefault(row["task_id"], {})[str(row["idx"])] = {
                "channel": row["channel"], "type": row["type"],
                "data": base64.b64encode(bytes(row["blob"])).decode("ascii"), "task_path": row["task_path"],
            }
        expected = {}
        for row in checkpoints:
            key = (row["thread_id"], row["checkpoint_ns"], row["checkpoint_id"])
            checkpoint = dict(row["checkpoint"])
            if checkpoint["id"] != row["checkpoint_id"]:
                raise ValueError("检查点载荷与主键不一致，停止迁移。")
            values = dict(checkpoint.get("channel_values") or {})
            for channel, version in checkpoint["channel_versions"].items():
                blob = blobs.get((*key[:2], channel, str(version)))
                if blob and blob["type"] != "empty":
                    try:
                        values[channel] = saver.serde.loads_typed((blob["type"], bytes(blob["blob"])))
                    except Exception as error:
                        raise ValueError("检查点通道数据损坏，停止迁移。") from error
            checkpoint["channel_values"] = values
            # 兼容旧格式中从父节点写入派发的任务，保留任务路径顺序。
            if checkpoint.get("v", 0) < 4 and not checkpoint.get("pending_sends"):
                checkpoint["pending_sends"] = [saver.serde.loads_typed((item["type"], bytes(item["blob"])))
                    for item in writes if item["thread_id"] == key[0] and item["checkpoint_ns"] == key[1]
                    and item["checkpoint_id"] == row["parent_checkpoint_id"] and item["channel"] == TASKS]
            config = {"configurable": {"thread_id": key[0], "checkpoint_ns": key[1],
                                       "checkpoint_id": row["parent_checkpoint_id"]}}
            saved = saver.put(config, checkpoint, row["metadata"], {})
            expected[key] = (saved, checkpoint, row["metadata"], row["parent_checkpoint_id"])

        for key, pending in expected_writes.items():
            # 原始索引不能从精简后的 PendingWrite 列表反推，按原值直接迁移。
            conn.execute("""INSERT INTO graph_checkpoints (thread_id,checkpoint_ns,checkpoint_id,pending_writes)
                VALUES (%s,%s,%s,%s) ON CONFLICT (thread_id,checkpoint_ns,checkpoint_id)
                DO UPDATE SET pending_writes=EXCLUDED.pending_writes""", (*key, Jsonb(pending)))
        for key, (config, checkpoint, metadata, parent) in expected.items():
            restored = saver.get_tuple(config)
            if restored.checkpoint != checkpoint or restored.metadata != metadata:
                raise ValueError("检查点迁移校验失败，停止删除旧表。")
            if (restored.parent_config or {}).get("configurable", {}).get("checkpoint_id") != parent:
                raise ValueError("父检查点迁移校验失败。")
        migrated_rows = conn.execute("SELECT * FROM graph_checkpoints").fetchall()
        actual_writes = 0
        for row in migrated_rows:
            key = (row["thread_id"], row["checkpoint_ns"], row["checkpoint_id"])
            if row["pending_writes"] != expected_writes.get(key, {}):
                raise ValueError("节点写入迁移校验失败。")
            for task in row["pending_writes"].values():
                actual_writes += len(task)
                for item in task.values():
                    saver.serde.loads_typed((item["type"], base64.b64decode(item["data"])))
        if len(migrated_rows) != len(set(expected) | set(expected_writes)) or actual_writes != len(writes):
            raise ValueError("检查点或节点写入数量校验失败。")
        for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints", "checkpoint_migrations"):
            conn.execute(sql.SQL("DROP TABLE {}").format(sql.Identifier(table)))
        return {"checkpoints": len(checkpoints), "writes": len(writes), "removed_tables": sorted(legacy)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", default="outputs/checkpoint-backups", help="旧表 SQL 备份目录")
    args = parser.parse_args()
    settings = get_settings()
    close_checkpointers()
    with get_connection(rows_as_dict=True) as conn:
        legacy = {row["tablename"] for row in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=%s AND tablename=ANY(%s)",
            (settings.DATABASE_SCHEMA, sorted(LEGACY_CHECKPOINT_TABLES)))}
        backup = None
        if legacy:
            pg_dump = shutil.which("pg_dump")
            if not pg_dump:
                raise RuntimeError("未找到 pg_dump，无法备份，未执行迁移。")
            backup_dir = Path(args.backup_dir).resolve()
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / ("checkpoints-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sql")
            command = [pg_dump, "--host", settings.DATABASE_HOST, "--port", str(settings.DATABASE_PORT),
                       "--username", settings.DATABASE_USER, "--dbname", settings.DATABASE_NAME,
                       "--no-password", "--no-owner", "--no-privileges", "--file", str(backup)]
            for table in sorted(legacy):
                qualified = '"' + settings.DATABASE_SCHEMA.replace('"', '""') + '"."' + table + '"'
                command.extend(["--table", qualified])
            environment = {**os.environ, "PGPASSWORD": settings.DATABASE_PASSWORD}
            subprocess.run(command, env=environment, check=True, capture_output=True, timeout=120)
            if not backup.exists() or backup.stat().st_size == 0:
                raise RuntimeError("旧表备份为空，未执行迁移。")
        result = migrate_checkpoints(conn)
    print(json.dumps({**result, "backup": str(backup) if backup else None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
