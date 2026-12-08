import asyncio
import logging
import time
import traceback
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from http.cookies import SimpleCookie


logger = logging.getLogger(__name__)
audit_context = ContextVar("audit_context", default=None)

ACTION_LABELS = {
    "create": "创建", "update": "更新", "delete": "删除", "update_user": "修改用户权限与状态",
    "login": "登录系统", "logout": "退出登录", "register": "注册账号", "update_profile": "修改个人信息",
    "change_password": "修改密码", "create_session": "创建会话", "activate_session": "切换会话", "delete_session": "删除会话",
    "approve": "批准操作", "reject": "拒绝操作", "booking_dates": "调整预订日期",
    "update_request": "申请修改订单", "cancel_request": "申请取消订单", "retry_request": "申请重试预订",
    "update_order": "修改订单", "cancel_order": "取消订单", "import_products": "批量导入产品",
    "upload_document": "上传文档", "index_document": "建立文档索引", "delete_document": "删除文档",
    "rebuild": "重建知识库索引", "retry": "重新处理文档", "search": "测试知识库检索",
    "test": "测试连接", "test_connection": "测试连接", "test_tool": "测试工具", "discover": "发现 MCP 工具",
    "sync": "同步 MCP 工具", "sync_approval": "同步飞书审批", "generate_plan": "生成旅行方案",
    "save_plan": "保存旅行方案", "plan_route": "规划出行路线", "runtime_error": "系统执行异常",
    "invoke_tool": "执行业务工具", "bootstrap_admin": "初始化管理员",
    "validate_import": "预校验产品导入", "sync_tools": "同步 MCP 工具",
    "chat": "与助手对话", "search_places": "搜索路线地点", "invoke_assistant": "调用助手",
}

ASSISTANT_LABELS = {"primary_assistant": "主助手", "update_flight": "交通助手", "book_hotel": "酒店助手",
                    "book_car_rental": "租车助手", "book_excursion": "行程助手"}


def audit_error(error):
    """保留实际错误原因，兼容业务层捕获异常后返回提示的情况。"""
    context = audit_context.get()
    if context is not None:
        context.update(error_message=str(error), error_type=type(error).__name__)
        if error.__traceback__:
            context["traceback"] = "".join(traceback.format_exception(error))


@contextmanager
def audit_assistant(agent_id, config):
    """在真实执行位置记录助手调用，兼容同步、流式及审批期间的只读查询。"""
    context = audit_context.get()
    if context is not None and agent_id not in context.setdefault("assistant_ids", []):
        context["assistant_ids"].append(agent_id)
    started = time.monotonic()
    details = {"agent_id": agent_id, "agent_name": ASSISTANT_LABELS.get(agent_id, agent_id)}
    try:
        yield
    except Exception as error:
        details.update(error=str(error), error_type=type(error).__name__, traceback="".join(traceback.format_exception(error)))
        raise
    finally:
        request = (config or {}).get("configurable", {})
        if context is not None or request.get("user_id"):
            try:
                from backend.app.admin.storage import audit
                from backend.app.db.database import get_connection

                details.update(session_id=request.get("thread_id"), duration_ms=round((time.monotonic() - started) * 1000))
                with get_connection() as conn:
                    audit(conn, request.get("user_id"), "invoke_assistant", "assistant_calls", agent_id,
                          category="chat", result="failed" if details.get("error") else "success", details=details,
                          summary="调用" + details["agent_name"])
            except Exception:
                logger.exception("记录助手调用审计失败")


def operation_for(request):
    """只采集有业务含义的操作，不记录聊天内容、轮询和静态资源请求。"""
    parts = request.url.path.strip("/").split("/")
    root = parts[0]
    if request.method == "GET":
        if parts == ["route-planning", "places"]:
            return "search_places", "routes", "", "travel"
        return None
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return None
    method_action = {"POST": "create", "PUT": "update", "PATCH": "update", "DELETE": "delete"}[request.method]
    if root == "admin" and len(parts) > 1 and parts[1] in {"users", "orders", "products", "knowledge", "documents", "agents", "tools", "mcp", "settings"}:
        action = parts[3].replace("-", "_") if len(parts) > 3 else method_action
        if parts[1:3] == ["products", "import"]:
            action = "import_products" if request.query_params.get("dry_run") == "false" else "validate_import"
        return action, parts[1], parts[2] if len(parts) > 2 else "", "configuration"
    if root == "auth" and len(parts) == 2:
        action = {"profile": "update_profile", "password": "change_password"}.get(parts[1], parts[1])
        return action, "users", "", "authentication"
    if root == "sessions":
        action = "activate_session" if len(parts) > 2 else "delete_session" if request.method == "DELETE" else "create_session"
        return action, "sessions", parts[1] if len(parts) > 1 else "", "session"
    if root == "orders" and len(parts) > 2:
        return parts[2].replace("-", "_"), "orders", parts[1], "order"
    if root in {"approve-action", "reject-action"}:
        return root.split("-")[0], "pending_actions", "", "approval"
    if parts == ["pending-action", "booking-dates"]:
        return "booking_dates", "pending_actions", "", "approval"
    if root == "feishu" and len(parts) == 4 and parts[1] == "approvals":
        return "sync_approval", "pending_actions", parts[2], "approval"
    if root == "travel-planning" and len(parts) == 2:
        return "save_plan" if parts[1] == "saved-plans" else "generate_plan", "travel_plans", "", "travel"
    if parts == ["route-planning", "routes"]:
        return "plan_route", "routes", "", "travel"
    if parts in (["chat"], ["chat", "stream"]):
        return "chat", "sessions", request.cookies.get("session_id", ""), "chat"
    return None


def response_cookie(response, name):
    for header in response.headers.getlist("set-cookie"):
        cookie = SimpleCookie()
        cookie.load(header)
        if name in cookie:
            return cookie[name].value
    return None


def finish_audit(context, operation, status_code):
    from backend.app.admin.storage import audit
    from backend.app.db.database import get_connection

    action, target_type, target_id, category = operation
    metadata = {key: value for key, value in context.items() if key not in {"actor_id", "event_ids", "started", "chat_started"}}
    duration_ms = round((time.monotonic() - context["started"]) * 1000)
    metadata.update(status_code=status_code, duration_ms=duration_ms, request_duration_ms=duration_ms)
    with get_connection() as conn:
        if context["event_ids"] and status_code < 400 and not context.get("error_message") and action != "chat":
            # 已有业务日志保留变更前后数据，只补充请求结果，避免一次操作重复记账。
            from psycopg.types.json import Jsonb
            updated = conn.execute("UPDATE operation_log SET details=%s || details WHERE id=ANY(%s)",
                                   (Jsonb(metadata), context["event_ids"])).rowcount
            if updated:
                return
        if context.get("error_message"):
            metadata["error"] = context["error_message"]
        elif status_code >= 400:
            metadata["error"] = {401: "登录失败或登录已过期", 403: "没有执行该操作的权限", 404: "操作对象不存在",
                                 409: "操作状态冲突", 422: "请求参数校验失败"}.get(status_code, f"操作失败（HTTP {status_code}）")
        elif action in {"approve", "reject"}:
            # 审批接口可能以 HTTP 200 返回未启用、无待办或繁忙，不能误记为已经执行成功。
            metadata["error"] = "审批未执行或尚未完成，请核对当前审批状态。"
        audit(conn, context.get("actor_id"), action, target_type,
              target_id or (context.get("actor_id", "") if target_type == "users" else ""),
              category=category, result="failed" if metadata.get("error") else "success", details=metadata,
              before=context.get("before_data"), after=context.get("after_data"),
              summary=context.get("summary") or ACTION_LABELS.get(action, action))


async def audit_user(auth_token):
    from backend.app.core.auth_manager import get_user_from_token

    try:
        return await asyncio.to_thread(get_user_from_token, auth_token)
    except Exception:
        # 身份快照属于审计附加信息，读取失败不能影响已经成功的注册或登录。
        logger.exception("读取操作审计身份失败")
        return None


async def audit_operations(request, call_next):
    operation = operation_for(request)
    if operation is None:
        return await call_next(request)
    context = {"request_id": uuid.uuid4().hex, "started": time.monotonic(), "event_ids": [],
               "started_at": datetime.now(timezone.utc).isoformat(), "method": request.method, "path": request.url.path,
               "actor_name": "未登录用户",
               "client_ip": request.client.host if request.client else ""}
    token = audit_context.set(context)
    status_code = 500
    try:
        user = await audit_user(request.cookies.get("auth_token"))
        if user:
            context.update(actor_id=user["id"], actor_name=user["username"])
        response = await call_next(request)
        status_code = response.status_code
        if operation[0] in {"login", "register"} and status_code < 400:
            user = await audit_user(response_cookie(response, "auth_token"))
            if user:
                context.update(actor_id=user["id"], actor_name=user["username"])
        if operation[0] == "create_session":
            operation = (operation[0], operation[1], response_cookie(response, "session_id") or "", operation[3])
        response.headers["X-Request-ID"] = context["request_id"]
        return response
    except Exception as error:
        audit_error(error)
        raise
    finally:
        try:
            # 聊天由实际执行任务收尾，SSE 返回响应头时业务可能尚未执行完成。
            if not context.get("chat_started"):
                await asyncio.to_thread(finish_audit, context, operation, status_code)
        except Exception:
            # 操作可能已经提交，审计失败不能将其伪装成业务失败并诱发重复提交。
            logger.exception("记录系统操作审计失败")
        audit_context.reset(token)
