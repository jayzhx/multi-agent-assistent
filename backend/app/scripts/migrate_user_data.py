#!/usr/bin/env python3
"""将旧 user_data JSON 会话幂等迁移到 PostgreSQL。"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


project_root = Path(__file__).resolve().parents[3]
source_directories = [project_root / "backend" / "app" / "data" / "legacy_user_data"]


def parse_time(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now()
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def resolve_user_id(cursor, session_id: str, data: Dict[str, Any]) -> Optional[int]:
    profile_id = data.get("user_profile", {}).get("id")
    candidate = profile_id
    if candidate is None and session_id.startswith("user-"):
        raw_id = session_id.removeprefix("user-")
        candidate = int(raw_id) if raw_id.isdigit() else None
    if candidate is None:
        return None
    cursor.execute("SELECT id FROM users WHERE id = %s", (candidate,))
    return candidate if cursor.fetchone() else None


def migrate_file(cursor, source_file: Path) -> Dict[str, int]:
    data = json.loads(source_file.read_text(encoding="utf-8"))
    session_id = data.get("session_id") or source_file.stem
    user_profile = data.get("user_profile") or {}
    config = data.get("config") or {}
    user_id = resolve_user_id(cursor, session_id, data)
    created_time = parse_time(data.get("created_time") or data.get("created_at"))

    cursor.execute(
        """
        INSERT INTO user_sessions (
            session_id, user_id, user_profile, config, created_time
        ) VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (session_id) DO UPDATE SET
            user_id = COALESCE(user_sessions.user_id, EXCLUDED.user_id),
            user_profile = CASE
                WHEN user_sessions.user_profile = '{}'::JSONB THEN EXCLUDED.user_profile
                ELSE user_sessions.user_profile
            END,
            config = CASE
                WHEN user_sessions.config = '{}'::JSONB THEN EXCLUDED.config
                ELSE user_sessions.config
            END
        """,
        (session_id, user_id, Jsonb(user_profile), Jsonb(config), created_time),
    )

    history_count = 0
    for index, item in enumerate(data.get("chat_history") or []):
        cursor.execute(
            """
            INSERT INTO chat_history (
                session_id, source_index, user_message, ai_response, created_time
            ) VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (session_id, source_index) DO NOTHING
            """,
            (
                session_id,
                index,
                str(item.get("user_message", "")),
                str(item.get("ai_response", "")),
                parse_time(item.get("timestamp")),
            ),
        )
        history_count += cursor.rowcount

    log_count = 0
    for index, item in enumerate(data.get("operation_log") or []):
        content = item.get("content", "")
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False, default=str)
        cursor.execute(
            """
            INSERT INTO operation_log (
                session_id, source_index, log_type, title, content, created_time
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id, source_index) DO NOTHING
            """,
            (
                session_id,
                index,
                item.get("type", "system_message"),
                item.get("title", "迁移日志"),
                content,
                parse_time(item.get("timestamp")),
            ),
        )
        log_count += cursor.rowcount

    pending_count = 0
    pending_action = data.get("pending_action")
    if pending_action:
        cursor.execute(
            """
            INSERT INTO pending_actions (session_id, action, decision)
            SELECT %s, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM pending_actions
                WHERE session_id = %s AND status IN ('pending', 'processing')
            )
            """,
            (
                session_id,
                Jsonb(pending_action),
                data.get("user_decision"),
                session_id,
            ),
        )
        pending_count = cursor.rowcount

    return {
        "sessions": 1,
        "history": history_count,
        "logs": log_count,
        "pending": pending_count,
    }


def migrate_session_files() -> Dict[str, int]:
    totals = {"files": 0, "skipped": 0, "sessions": 0, "history": 0, "logs": 0, "pending": 0}
    source_files = {
        source_file.resolve()
        for directory in source_directories
        if directory.exists()
        for source_file in directory.glob("*.json")
    }

    with get_connection() as conn:
        with conn.cursor() as cursor:
            for source_file in sorted(source_files):
                totals["files"] += 1
                try:
                    result = migrate_file(cursor, source_file)
                except (json.JSONDecodeError, OSError, TypeError, ValueError):
                    totals["skipped"] += 1
                    continue
                for key, value in result.items():
                    totals[key] += value
    return totals


if __name__ == "__main__":
    migration = migrate_session_files()
    print(
        "会话迁移完成："
        f"文件 {migration['files']}，跳过 {migration['skipped']}，"
        f"消息 {migration['history']}，日志 {migration['logs']}，"
        f"待审批 {migration['pending']}。"
    )
