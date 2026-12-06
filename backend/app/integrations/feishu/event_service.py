import asyncio
import logging

from backend.app.services.chat_service import process_user_decision
from backend.app.integrations.feishu.approval_service import get_approval_instance
from backend.app.db.user_data_manager import (
    add_operation_log,
    get_action_by_external_instance,
    get_user_session,
    update_external_approval_status,
    update_user_chat_history,
)


class FeishuEventMappingError(LookupError):
    pass


async def apply_feishu_status(instance_code: str, external_status: str) -> str:
    """将飞书审批终态映射为本地审批决策。"""
    normalized_status = external_status.upper()
    action = get_action_by_external_instance(instance_code)
    if action is None:
        raise FeishuEventMappingError("未找到对应的本地审批动作。")

    if normalized_status == "APPROVED" and action["status"] == "pending":
        # 飞书可能因审批人为空而自动通过，必须核验真实人工通过记录。
        instance = await get_approval_instance(instance_code)
        manually_approved = instance.get("status") == "APPROVED" and any(
            item.get("type") == "PASS" and (item.get("user_id") or item.get("open_id"))
            for item in instance.get("timeline", [])
        )
        if not manually_approved:
            message = "飞书审批缺少人工通过记录，已拦截自动执行；请在审批页面核对后手动批准或拒绝。"
            update_external_approval_status(instance_code, "AUTO_APPROVED")
            if action.get("external_status") != "AUTO_APPROVED":
                add_operation_log(action["session_id"], {"type": "error", "title": "飞书自动通过已拦截", "content": message})
            return message

    update_external_approval_status(instance_code, normalized_status)
    decisions = {
        "APPROVED": "approve",
        "REJECTED": "reject",
    }
    decision = decisions.get(normalized_status)
    if decision is None:
        return f"飞书审批状态已同步为 {normalized_status}。"
    if action["status"] != "pending":
        return "该审批已处理或已失效。"

    session = get_user_session(action["session_id"])
    response = await process_user_decision(
        {
            "session_id": action["session_id"],
            "config": session.get("config") or {},
            "expected_request_id": action["action"].get("request_id"),
            "lock_wait_seconds": 30,
        },
        decision,
    )
    if response not in {"该审批已处理或已失效。", "未找到待处理操作。", "当前会话正在处理其他请求，请稍后重试。"}:
        update_user_chat_history(action["session_id"], "[飞书审批通过]" if decision == "approve" else "[飞书审批拒绝]", response)
    return response


async def replay_pending_events():
    """重放已落库但尚未领取的飞书终态，覆盖锁超时和进程重启。"""
    from backend.app.db.database import get_connection

    def pending_events():
        with get_connection() as conn:
            return conn.execute("""SELECT external_instance_code,external_status FROM pending_actions
                WHERE status='pending' AND provider='feishu'
                  AND external_status IN ('APPROVED','REJECTED') AND external_instance_code IS NOT NULL"""
            ).fetchall()

    while True:
        try:
            rows = await asyncio.to_thread(pending_events)
            for instance_code, status in rows:
                await apply_feishu_status(instance_code, status)
        except Exception:
            logging.getLogger(__name__).exception("重放飞书审批终态失败")
        await asyncio.sleep(5)
