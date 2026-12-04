from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.admin.storage import redact
from backend.app.agents.tools.orders import get_user_id
from backend.app.db.database import get_connection
from backend.app.integrations.feishu.approval_summary import build_approval_details, summarize_approval_details
from backend.app.services.order_service import get_order_detail


@tool
def fetch_pending_action(*, config: RunnableConfig) -> dict:
    """只读查询当前登录用户、当前会话的待审批或处理中操作及业务摘要，不批准、拒绝或执行操作。"""
    user_id = get_user_id(config)
    session_id = config.get("configurable", {}).get("thread_id")
    with get_connection(rows_as_dict=True) as conn:
        if not session_id or not conn.execute(
            "SELECT 1 FROM user_sessions WHERE session_id=%s AND user_id=%s", (session_id, user_id)
        ).fetchone():
            raise ValueError("会话不存在或不属于当前用户。")
        row = conn.execute("""SELECT id,action,status,provider,external_status,created_time FROM pending_actions
            WHERE session_id=%s AND status IN ('pending','processing')
            ORDER BY created_time DESC,id DESC LIMIT 1""", (session_id,)).fetchone()
    if not row:
        return {"pending_action": None, "message": "当前会话没有待审批或处理中的操作。"}
    action = redact(row["action"])
    details_available = True
    try:
        # 生成摘要前校验关联订单归属，避免错误的待审批参数泄露其他用户订单。
        for call in action.get("tool_calls") or []:
            order_id = (call.get("args") or {}).get("order_id")
            if order_id is not None:
                get_order_detail(user_id, int(order_id))
        details = build_approval_details(action)
    except (ValueError, TypeError, KeyError):
        # 产品停用或关联订单不可读取时，仍保留当前用户自己的审批编号与状态。
        details, details_available = [], False
    return {"pending_action": {
        "id": row["id"], "status": row["status"], "provider": row["provider"],
        "external_status": row["external_status"], "created_time": row["created_time"].isoformat(),
        "details_available": details_available, "approval_details": details,
        "approval_summary": summarize_approval_details(details) if details_available else
            "业务详情暂不可用，请核对关联产品或订单信息；当前审批状态仍以本次查询记录为准。",
    }, "message": "本次仅查询已保存的审批信息，未批准、拒绝或执行业务。"}
