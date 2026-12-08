import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


def serialize_time(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def normalize_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def ensure_session(session_id: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_sessions (session_id)
                VALUES (%s)
                ON CONFLICT (session_id) DO NOTHING
                """,
                (session_id,),
            )


def build_default_session(session_id: str) -> Dict[str, Any]:
    return {
        "session_id": session_id,
        "chat_history": [],
        "pending_action": None,
        "user_decision": None,
        "operation_log": [],
        "created_time": datetime.now().isoformat(),
        "user_profile": {},
        "config": {},
    }


def get_user_session(session_id: str) -> Dict[str, Any]:
    """从 PostgreSQL 读取完整会话数据。"""
    ensure_session(session_id)
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT session_id, user_id, user_profile, config, created_time
                FROM user_sessions
                WHERE session_id = %s
                """,
                (session_id,),
            )
            session = cursor.fetchone()
            cursor.execute(
                """
                SELECT id, user_message, ai_response, created_time
                FROM chat_history
                WHERE session_id = %s
                ORDER BY created_time, id
                """,
                (session_id,),
            )
            history = cursor.fetchall()
            cursor.execute(
                """
                SELECT action, decision
                FROM pending_actions
                WHERE session_id = %s AND status = 'pending'
                ORDER BY created_time DESC, id DESC
                LIMIT 1
                """,
                (session_id,),
            )
            pending = cursor.fetchone()
            cursor.execute(
                """
                SELECT log_type, title, content, created_time
                FROM operation_log
                WHERE session_id = %s
                ORDER BY created_time, id
                """,
                (session_id,),
            )
            logs = cursor.fetchall()

    traces = {}
    for item in logs:
        if item["log_type"] == "response_trace":
            trace = json.loads(item["content"])
            traces[trace["history_id"]] = trace

    config = dict(session["config"])
    if session["user_id"] is not None:
        # 旧会话可能保存已移除的乘机人编号，运行时始终以会话所属用户为准。
        config.update(user_id=session["user_id"], passenger_id=f"user-{session['user_id']}")
    return {
        "session_id": session["session_id"],
        "chat_history": [
            {
                "timestamp": serialize_time(item["created_time"]),
                "user_message": item["user_message"],
                "ai_response": item["ai_response"],
                "steps": traces.get(item["id"], {}).get("steps", []),
                "result_sets": traces.get(item["id"], {}).get("result_sets", []),
                "booking_drafts": traces.get(item["id"], {}).get("booking_drafts", []),
            }
            for item in history
        ],
        "pending_action": pending["action"] if pending else None,
        "user_decision": pending["decision"] if pending else None,
        "operation_log": [
            {
                "type": item["log_type"],
                "title": item["title"],
                "content": item["content"],
                "timestamp": serialize_time(item["created_time"]),
            }
            for item in logs
        ],
        "created_time": serialize_time(session["created_time"]),
        "user_profile": session["user_profile"],
        "config": config,
    }


def session_belongs_to_user(session_id: str, user_id: int) -> bool:
    """检查会话是否属于当前登录用户。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM user_sessions WHERE session_id = %s AND user_id = %s",
                (session_id, user_id),
            )
            return cursor.fetchone() is not None


def get_user_sessions(user_id: int) -> List[Dict[str, Any]]:
    """返回用户的会话列表，标题取第一条用户消息。"""
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT s.session_id,
                       COALESCE(first_message.user_message, '新对话') AS title,
                       COUNT(h.id) AS message_count,
                       COALESCE(MAX(h.created_time), s.created_time) AS updated_time
                FROM user_sessions s
                LEFT JOIN chat_history h ON h.session_id = s.session_id
                LEFT JOIN LATERAL (
                    SELECT user_message
                    FROM chat_history
                    WHERE session_id = s.session_id
                    ORDER BY created_time, id
                    LIMIT 1
                ) first_message ON TRUE
                WHERE s.user_id = %s
                GROUP BY s.session_id, s.created_time, first_message.user_message
                ORDER BY updated_time DESC, s.session_id DESC
                """,
                (user_id,),
            )
            rows = cursor.fetchall()
    return [
        {
            "session_id": row["session_id"],
            "title": row["title"][:24],
            "message_count": row["message_count"],
            "updated_time": serialize_time(row["updated_time"]),
        }
        for row in rows
    ]


def get_latest_user_session_id(user_id: int) -> Optional[str]:
    sessions = get_user_sessions(user_id)
    return sessions[0]["session_id"] if sessions else None


def delete_user_session(session_id: str, user_id: int) -> bool:
    """校验归属后删除聊天及图状态，保留业务审计日志。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT session_id FROM user_sessions WHERE session_id=%s AND user_id=%s FOR UPDATE",
                (session_id, user_id),
            )
            if cursor.fetchone() is None:
                return False
            cursor.execute(
                "SELECT 1 FROM pending_actions WHERE session_id=%s AND status IN ('pending', 'processing') LIMIT 1",
                (session_id,),
            )
            if cursor.fetchone() is not None:
                raise ValueError("此会话有未完成审批，请先处理后再删除。")
            cursor.execute("DELETE FROM graph_checkpoints WHERE thread_id=%s", (session_id,))
            cursor.execute("DELETE FROM operation_log WHERE session_id=%s AND log_type='response_trace'", (session_id,))
            cursor.execute("DELETE FROM user_sessions WHERE session_id=%s AND user_id=%s", (session_id, user_id))
    return True


def sync_session_identity(
    session_id: str,
    user_profile: Dict[str, Any],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """将登录用户身份同步到 PostgreSQL 会话。"""
    user_id = user_profile.get("id")
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_sessions (
                    session_id, user_id, user_profile, config
                ) VALUES (%s, %s, %s, %s)
                ON CONFLICT (session_id) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    user_profile = EXCLUDED.user_profile,
                    config = EXCLUDED.config
                """,
                (session_id, user_id, Jsonb(user_profile), Jsonb(config)),
            )
    return get_user_session(session_id)


def update_user_chat_history(
    session_id: str, user_message: str, ai_response: str, *, steps: Optional[List[Dict[str, Any]]] = None,
    result_sets: Optional[List[Dict[str, Any]]] = None, booking_drafts: Optional[List[Dict[str, Any]]] = None
) -> None:
    ensure_session(session_id)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO chat_history (session_id, user_message, ai_response)
                VALUES (%s, %s, %s)
                RETURNING id
                """,
                (session_id, user_message, ai_response),
            )
            history_id = cursor.fetchone()[0]
            if steps or result_sets or booking_drafts:
                # 流程与回答在同一事务内保存，复用日志表，无需变更数据库结构。
                cursor.execute(
                    """INSERT INTO operation_log (session_id, log_type, title, content)
                       VALUES (%s, 'response_trace', '本轮处理流程', %s)""",
                    (session_id, json.dumps({"history_id": history_id, "steps": steps or [],
                        "result_sets": result_sets or [], "booking_drafts": booking_drafts or []}, ensure_ascii=False)),
                )


def set_pending_action(session_id: str, action_details: Dict[str, Any]) -> int:
    """创建新的待审批动作，并取消该会话之前未完成的动作。"""
    action_details = {**action_details, "request_id": action_details.get("request_id") or uuid.uuid4().hex}
    ensure_session(session_id)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET status = 'cancelled', resolved_time = CURRENT_TIMESTAMP
                WHERE session_id = %s AND status IN ('pending', 'processing')
                """,
                (session_id,),
            )
            cursor.execute(
                """
                INSERT INTO pending_actions (session_id, action)
                VALUES (%s, %s)
                RETURNING id
                """,
                (session_id, Jsonb(action_details)),
            )
            return cursor.fetchone()[0]


def get_pending_action(session_id: str) -> Optional[Dict[str, Any]]:
    ensure_session(session_id)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT action
                FROM pending_actions
                WHERE session_id = %s AND status = 'pending'
                ORDER BY created_time DESC, id DESC
                LIMIT 1
                """,
                (session_id,),
            )
            row = cursor.fetchone()
    return row[0] if row else None


def get_pending_action_record(session_id: str) -> Optional[Dict[str, Any]]:
    """读取待审批动作及其外部审批信息。"""
    ensure_session(session_id)
    with get_connection(rows_as_dict=True) as conn:
        row = conn.execute("""SELECT id, action, provider, external_instance_code
            FROM pending_actions WHERE session_id=%s AND status='pending'
            ORDER BY created_time DESC, id DESC LIMIT 1""", (session_id,)).fetchone()
    return dict(row) if row else None


def update_pending_action(session_id: str, action: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """更新待审批参数并清除旧的外部审批绑定。"""
    with get_connection(rows_as_dict=True) as conn:
        row = conn.execute("""SELECT id, provider, external_instance_code
            FROM pending_actions WHERE session_id=%s AND status='pending'
            ORDER BY created_time DESC, id DESC LIMIT 1 FOR UPDATE""", (session_id,)).fetchone()
        if not row:
            return None
        conn.execute("""UPDATE pending_actions SET action=%s, provider='web',
            external_instance_code=NULL, external_task_id=NULL, external_status=NULL,
            external_approver_user_id=NULL, external_approver_id_type=NULL,
            updated_time=CURRENT_TIMESTAMP WHERE id=%s""", (Jsonb(action), row["id"]))
    return dict(row)


def get_processing_action(session_id: str) -> Optional[Dict[str, Any]]:
    """读取尚未结算的动作，供取得会话锁后的恢复流程核对。"""
    with get_connection(rows_as_dict=True) as conn:
        return conn.execute("""SELECT action,decision FROM pending_actions
            WHERE session_id=%s AND status='processing' ORDER BY created_time DESC,id DESC LIMIT 1""",
            (session_id,)).fetchone()


def record_action_decision(session_id: str, decision: str) -> None:
    with get_connection() as conn:
        conn.execute("""UPDATE pending_actions SET decision=%s
            WHERE session_id=%s AND status='processing'""", (decision, session_id))


def claim_pending_action(session_id: str) -> Optional[Dict[str, Any]]:
    """原子领取待审批动作，避免重复批准并发执行。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET status = 'processing'
                WHERE id = (
                    SELECT id
                    FROM pending_actions
                    WHERE session_id = %s AND status = 'pending'
                    ORDER BY created_time DESC, id DESC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING action
                """,
                (session_id,),
            )
            row = cursor.fetchone()
    return row[0] if row else None


def resolve_pending_action(
    session_id: str,
    decision: str,
    *,
    error_message: Optional[str] = None,
) -> None:
    status = "failed" if error_message else ("approved" if decision == "approve" else "rejected")
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET status = %s,
                    decision = %s,
                    error_message = %s,
                    resolved_time = CURRENT_TIMESTAMP
                WHERE id = (
                    SELECT id
                    FROM pending_actions
                    WHERE session_id = %s AND status = 'processing'
                    ORDER BY created_time DESC, id DESC
                    LIMIT 1
                )
                RETURNING id
                """,
                (status, decision, error_message, session_id),
            )
            resolved = cursor.fetchone()
            if resolved:
                from backend.app.admin.storage import audit
                cursor.execute("SELECT user_id FROM user_sessions WHERE session_id=%s", (session_id,))
                owner = cursor.fetchone()
                audit(conn, owner[0] if owner else None, decision, "pending_actions", resolved[0], category="approval",
                      result="failed" if error_message else "success", after={"status": status, "session_id": session_id})


def clear_pending_action(session_id: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET status = 'cancelled', resolved_time = CURRENT_TIMESTAMP
                WHERE session_id = %s AND status IN ('pending', 'processing')
                """,
                (session_id,),
            )


def set_user_decision(session_id: str, decision: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET decision = %s
                WHERE id = (
                    SELECT id FROM pending_actions
                    WHERE session_id = %s AND status IN ('pending', 'processing')
                    ORDER BY created_time DESC, id DESC LIMIT 1
                )
                """,
                (decision, session_id),
            )


def get_user_decision(session_id: str) -> Optional[str]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT decision FROM pending_actions
                WHERE session_id = %s AND status IN ('pending', 'processing')
                ORDER BY created_time DESC, id DESC LIMIT 1
                """,
                (session_id,),
            )
            row = cursor.fetchone()
    return row[0] if row else None


def clear_user_decision(session_id: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions SET decision = NULL
                WHERE session_id = %s AND status = 'pending'
                """,
                (session_id,),
            )


def add_operation_log(session_id: str, log_entry: Dict[str, Any]) -> None:
    ensure_session(session_id)
    timestamp = log_entry.get("timestamp")
    created_time = datetime.fromisoformat(timestamp) if timestamp else datetime.now(timezone.utc)
    if created_time.tzinfo is None:
        # 兼容旧调用传入的北京时间，禁止由数据库连接时区解释本地时间。
        created_time = created_time.replace(tzinfo=timezone(timedelta(hours=8)))
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO operation_log (
                    session_id, log_type, title, content, created_time
                ) VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    session_id,
                    log_entry.get("type", "system_message"),
                    log_entry.get("title", "操作日志"),
                    normalize_content(log_entry.get("content", "")),
                    created_time,
                ),
            )
            if log_entry.get("type") == "error":
                from backend.app.admin.storage import audit
                cursor.execute("SELECT user_id FROM user_sessions WHERE session_id=%s", (session_id,))
                owner = cursor.fetchone()
                audit(conn, owner[0] if owner else None, "runtime_error", "sessions", session_id,
                      category="tool_error", result="failed", summary=log_entry.get("title", "运行错误"),
                      details={"session_id": session_id, "error": normalize_content(log_entry.get("content", ""))})


def get_operation_log(session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    ensure_session(session_id)
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT log_type, title, content, created_time
                FROM operation_log
                WHERE session_id = %s
                ORDER BY created_time DESC, id DESC
                LIMIT %s
                """,
                (session_id, limit),
            )
            rows = cursor.fetchall()
    return [
        {
            "type": row["log_type"],
            "title": row["title"],
            "content": row["content"],
            "timestamp": serialize_time(row["created_time"]),
        }
        for row in reversed(rows)
    ]


def clear_operation_log(session_id: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM operation_log WHERE session_id = %s", (session_id,))


def attach_external_approval(
    action_id: int,
    *,
    provider: str,
    instance_code: str,
    task_id: Optional[str] = None,
    external_status: Optional[str] = None,
) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET provider = %s,
                    external_instance_code = %s,
                    external_task_id = %s,
                    external_status = %s
                WHERE id = %s
                """,
                (provider, instance_code, task_id, external_status, action_id),
            )


def get_action_by_external_instance(instance_code: str) -> Optional[Dict[str, Any]]:
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, session_id, action, status, decision, provider,
                       external_instance_code, external_task_id,
                       external_approver_user_id, external_approver_id_type,
                       external_status
                FROM pending_actions
                WHERE external_instance_code = %s
                """,
                (instance_code,),
            )
            row = cursor.fetchone()
    return dict(row) if row else None


def attach_external_approval_task(
    instance_code: str,
    task_id: str,
    approver_id: Optional[str],
    approver_id_type: Optional[str],
) -> None:
    """保存飞书审批任务，供后续任务操作使用。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET external_task_id = %s,
                    external_approver_user_id = %s,
                    external_approver_id_type = %s
                WHERE external_instance_code = %s
                """,
                (task_id, approver_id, approver_id_type, instance_code),
            )


def update_external_approval_status(instance_code: str, external_status: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE pending_actions
                SET external_status = %s
                WHERE external_instance_code = %s
                """,
                (external_status, instance_code),
            )
