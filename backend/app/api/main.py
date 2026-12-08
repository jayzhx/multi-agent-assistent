from fastapi import FastAPI, Request, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from datetime import date, datetime, timezone
import uuid
import asyncio
import json
from typing import Literal
from contextlib import asynccontextmanager

from backend.app.services.chat_service import (
    process_user_decision,
    process_user_message,
)
from backend.app.services.order_service import (
    get_order_detail,
    query_user_orders,
)
from backend.app.core.settings import get_settings
from backend.app.core.operation_audit import audit_context, audit_error, audit_operations, finish_audit, logger as audit_logger
from backend.app.api.route_planning import create_router as create_route_planning_router
from backend.app.api.travel_planning import create_router as create_travel_planning_router
from backend.app.core.humanloop_manager import approvals_enabled
from backend.app.schemas.api import (
    ApprovalDecision,
    AuthPayload,
    ChatMessage,
    OrderUpdatePayload,
    PasswordChangePayload,
    ProfileUpdatePayload,
    RegisterPayload,
    ApprovalBookingDatesPayload,
)
from backend.app.db.user_data_manager import (
    delete_user_session,
    get_latest_user_session_id,
    get_user_session,
    get_user_sessions,
    session_belongs_to_user,
    sync_session_identity,
    update_user_chat_history,
    get_pending_action,
    get_pending_action_record,
    get_operation_log,
    set_pending_action,
    update_pending_action,
)
from backend.app.core.auth_manager import (
    initialize_auth_schema,
    create_user,
    authenticate_user,
    create_auth_token,
    get_user_from_token,
    update_user_profile,
    change_user_password,
)
from backend.app.integrations.feishu.approval_service import (
    FeishuApprovalError,
    cancel_approval_instance,
    check_feishu_readiness,
    create_approval_instance,
    get_approval_instance,
)
from backend.app.integrations.feishu.approval_summary import (
    build_approval_details,
    summarize_approval_details,
)
from backend.app.integrations.feishu.event_service import (
    FeishuEventMappingError,
    apply_feishu_status,
)

# 加载环境变量
settings = get_settings()

@asynccontextmanager
async def lifespan(app):
    from backend.app.integrations.feishu.event_service import replay_pending_events
    replay_task = asyncio.create_task(replay_pending_events())
    try:
        yield
    finally:
        from contextlib import suppress
        replay_task.cancel()
        with suppress(asyncio.CancelledError):
            await replay_task
        from backend.app.db.checkpoints import close_checkpointers
        await asyncio.to_thread(close_checkpointers)


app = FastAPI(lifespan=lifespan)
app.middleware("http")(audit_operations)


@app.exception_handler(StarletteHTTPException)
async def audit_http_error(request, error):
    context = audit_context.get()
    if context is not None and not context.get("error_message"):
        context["error_message"] = error.detail
    return await http_exception_handler(request, error)


@app.exception_handler(RequestValidationError)
async def audit_validation_error(request, error):
    context = audit_context.get()
    if context is not None:
        # 校验输入可能包含密码，审计仅保存字段路径与错误原因。
        context["error_message"] = [{key: item[key] for key in ("loc", "msg", "type")} for item in error.errors()]
    return await request_validation_exception_handler(request, error)


initialize_auth_schema()

from backend.app.admin.catalog import seed_catalog
from backend.app.admin.routes import router as admin_router
from backend.app.admin.runtime import apply_settings

seed_catalog()
apply_settings()
app.include_router(admin_router)

configured_origins = [
    origin.strip()
    for origin in settings.FRONTEND_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_origins,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def build_public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "passenger_id": user["passenger_id"],
        "created_time": user["created_time"],
        "roles": user["roles"],
        "status": user["status"],
    }


def apply_auth_cookie(response: JSONResponse, user_id: int):
    auth_token = create_auth_token(user_id)
    response.set_cookie(
        key="auth_token",
        value=auth_token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )


def clear_auth_cookie(response: JSONResponse):
    response.delete_cookie("auth_token")
    response.delete_cookie("session_id")


def apply_session_cookie(response: JSONResponse, session_id: str) -> None:
    response.set_cookie(
        key="session_id",
        value=session_id,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )


def build_public_pending_action(action: dict) -> dict:
    """为审批界面补充可读摘要，同时保留原始工具参数供执行。"""
    approval_details = build_approval_details(action)
    return {
        **action,
        "approval_summary": summarize_approval_details(approval_details),
        "approval_details": approval_details,
    }


@asynccontextmanager
async def pending_approval_lock(session_id: str):
    """使用与聊天相同的会话锁，串行校验草稿和保存审批。"""
    from backend.app.db.session_lock import SessionBusyError, session_lock
    from backend.app.db.user_data_manager import get_processing_action
    try:
        async with session_lock(session_id):
            if get_pending_action(session_id) or get_processing_action(session_id):
                raise HTTPException(409, "当前会话已有待审批操作，请先处理。")
            yield
    except SessionBusyError as error:
        raise HTTPException(409, str(error)) from error


async def create_pending_approval(session_id: str, action: dict) -> dict:
    async with pending_approval_lock(session_id):
        return await _create_pending_approval(session_id, action)


async def _create_pending_approval(session_id: str, action: dict) -> dict:
    """保存待审批动作，并在配置完整时同步创建飞书实例。"""
    from backend.app.services.travel_actions import assert_unused_booking_drafts
    try:
        snapshots = action.get('booking_snapshots') or {}
        assert_unused_booking_drafts(snapshots, session_id)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    now = datetime.now(timezone.utc)
    if any(datetime.fromisoformat(snapshot['expires_at']) <= now for snapshot in snapshots.values()):
        raise HTTPException(422, "候选报价已过期，请重新查询后选择。")
    action_id = set_pending_action(session_id, action)
    instance_code = None
    try:
        instance_code = await create_approval_instance(action_id, action)
    except FeishuApprovalError as error:
        from backend.app.db.user_data_manager import add_operation_log
        add_operation_log(session_id, {
            "type": "error",
            "title": "飞书审批创建失败",
            "content": str(error),
        })
    return {
        "pending_action": build_public_pending_action(action),
        "action_id": action_id,
        "feishu_instance_code": instance_code,
    }


def get_current_user(request: Request) -> dict:
    auth_token = request.cookies.get("auth_token")
    current_user = get_user_from_token(auth_token)
    if current_user is None:
        raise HTTPException(status_code=401, detail="请先登录后再继续操作。")
    return current_user


app.include_router(create_route_planning_router(get_current_user))
app.include_router(create_travel_planning_router(get_current_user))


def build_session_data(session_id: str, current_user: dict) -> dict:
    config = {
        "thread_id": session_id,
        "passenger_id": current_user["passenger_id"],
        "user_id": current_user["id"],
    }
    user_profile = build_public_user(current_user)

    # 将登录用户身份同步到当前会话，避免仍然使用匿名默认乘机人。
    session_data = sync_session_identity(session_id, user_profile, config)

    return {
        "session_id": session_id,
        "config": config,
        "user": user_profile,
        "user_data": session_data
    }


def get_session_data(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """读取当前用户选中的会话，无效 Cookie 自动回退到最近会话。"""
    requested_session_id = request.cookies.get("session_id")
    session_id = requested_session_id
    if not session_id or not session_belongs_to_user(session_id, current_user["id"]):
        session_id = get_latest_user_session_id(current_user["id"])
    if not session_id:
        session_id = f"user-{current_user['id']}"
    return build_session_data(session_id, current_user)


@app.post("/auth/register")
async def register(register_payload: RegisterPayload):
    """Create a user and start a logged-in session."""
    try:
        current_user = create_user(
            register_payload.username,
            register_payload.password,
        )
    except ValueError as error:
        return JSONResponse(content={"error": str(error)}, status_code=400)

    response = JSONResponse(content={"user": build_public_user(current_user)})
    apply_auth_cookie(response, current_user["id"])
    apply_session_cookie(response, f"user-{current_user['id']}")
    return response


@app.post("/auth/login")
async def login(auth_payload: AuthPayload):
    """Authenticate user and return login state."""
    context = audit_context.get()
    if context is not None:
        context["attempted_account"] = auth_payload.username
    current_user = authenticate_user(auth_payload.username, auth_payload.password)
    if current_user is None:
        return JSONResponse(content={"error": "用户名或密码错误。"}, status_code=401)

    response = JSONResponse(content={"user": build_public_user(current_user)})
    apply_auth_cookie(response, current_user["id"])
    session_id = get_latest_user_session_id(current_user["id"]) or f"user-{current_user['id']}"
    apply_session_cookie(response, session_id)
    return response


@app.post("/auth/logout")
async def logout():
    """Clear current login state."""
    response = JSONResponse(content={"success": True})
    clear_auth_cookie(response)
    return response


@app.get("/auth/me")
async def get_current_user_endpoint(request: Request):
    """Return current authenticated user info."""
    current_user = get_user_from_token(request.cookies.get("auth_token"))
    if current_user is None:
        return JSONResponse(content={"authenticated": False})

    response = JSONResponse(content={
        "authenticated": True,
        "user": build_public_user(current_user),
    })
    requested_session_id = request.cookies.get("session_id")
    session_id = requested_session_id
    if not session_id or not session_belongs_to_user(session_id, current_user["id"]):
        session_id = get_latest_user_session_id(current_user["id"]) or f"user-{current_user['id']}"
    apply_session_cookie(response, session_id)
    return response

@app.patch("/auth/profile")
async def update_current_profile(payload: ProfileUpdatePayload, current_user: dict = Depends(get_current_user)):
    """修改当前登录用户的个人信息。"""
    try:
        user = update_user_profile(current_user["id"], payload.username)
    except ValueError as error:
        return JSONResponse(content={"error": str(error)}, status_code=400)
    context = audit_context.get()
    if context is not None:
        context.update(before_data=build_public_user(current_user), after_data=build_public_user(user))
    return {"user": build_public_user(user)}


@app.post("/auth/password")
async def update_current_password(payload: PasswordChangePayload, current_user: dict = Depends(get_current_user)):
    """校验旧密码后修改当前账号的登录密码。"""
    try:
        change_user_password(current_user["id"], payload.current_password, payload.new_password)
    except ValueError as error:
        return JSONResponse(content={"error": str(error)}, status_code=400)
    return {"success": True}


@app.get("/")
async def get_chat_page():
    """返回当前 API 服务状态。"""
    return JSONResponse(content={
        "service": "multi-agent-assistent-api",
        "approvals_enabled": settings.ENABLE_APPROVALS,
    })

@app.get("/session")
async def get_session_endpoint(session_data: dict = Depends(get_session_data)):
    """Return current session data for standalone frontends."""
    response = JSONResponse(content={
        "session_id": session_data["session_id"],
        "user": session_data["user"],
        "chat_history": session_data["user_data"].get("chat_history", []),
        "approvals_enabled": settings.ENABLE_APPROVALS,
    })
    apply_session_cookie(response, session_data["session_id"])
    return response


@app.get("/sessions")
async def get_sessions_endpoint(session_data: dict = Depends(get_session_data)):
    """返回当前用户的全部会话。"""
    return JSONResponse(content={
        "sessions": get_user_sessions(session_data["user"]["id"]),
        "active_session_id": session_data["session_id"],
    })


@app.post("/sessions")
async def create_session_endpoint(current_user: dict = Depends(get_current_user)):
    """创建并激活一个新的独立会话。"""
    session_id = f"user-{current_user['id']}-{uuid.uuid4().hex}"
    session_data = build_session_data(session_id, current_user)
    response = JSONResponse(content={
        "session_id": session_id,
        "chat_history": session_data["user_data"].get("chat_history", []),
        "approvals_enabled": settings.ENABLE_APPROVALS,
    })
    apply_session_cookie(response, session_id)
    return response


@app.post("/sessions/{session_id}/activate")
async def activate_session_endpoint(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    """校验归属后切换当前会话。"""
    if not session_belongs_to_user(session_id, current_user["id"]):
        raise HTTPException(status_code=404, detail="会话不存在或不属于当前用户。")
    session_data = build_session_data(session_id, current_user)
    response = JSONResponse(content={
        "session_id": session_id,
        "chat_history": session_data["user_data"].get("chat_history", []),
        "approvals_enabled": settings.ENABLE_APPROVALS,
    })
    apply_session_cookie(response, session_id)
    return response

@app.delete("/sessions/{session_id}")
async def delete_session_endpoint(
    session_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """只删除当前用户的会话，避免与正在执行的聊天或审批冲突。"""
    from backend.app.db.session_lock import SessionBusyError, session_lock
    if not session_belongs_to_user(session_id, current_user["id"]):
        raise HTTPException(404, "会话不存在或不属于当前用户。")
    try:
        async with session_lock(session_id):
            if not await asyncio.to_thread(delete_user_session, session_id, current_user["id"]):
                raise HTTPException(404, "会话不存在或不属于当前用户。")
    except (SessionBusyError, ValueError) as error:
        raise HTTPException(409, str(error)) from error
    response = JSONResponse(content={"success": True})
    if request.cookies.get("session_id") == session_id:
        response.delete_cookie("session_id")
    return response


async def process_chat_turn(session_data, chat_message, forward=None):
    context = audit_context.get()
    if context is not None:
        context.update(chat_started=True, session_id=session_data["session_id"])
    try:
        return await _process_chat_turn(session_data, chat_message, forward)
    except Exception as error:
        audit_error(error)
        raise
    finally:
        if context is not None:
            try:
                await asyncio.to_thread(finish_audit, context, ("chat", "sessions", session_data["session_id"], "chat"),
                                        500 if context.get("error_message") else 200)
            except Exception:
                audit_logger.exception("记录对话审计失败")


async def _process_chat_turn(session_data, chat_message, forward=None):
    """为两个聊天入口收集本轮卡片并保存会话历史。"""
    steps = {}
    result_sets = {}
    booking_drafts = {}

    async def emit(event):
        if event["type"] == "step":
            steps[event["id"]] = {**event, "timestamp": datetime.now().isoformat()}
        elif event["type"] == "travel_results":
            result_sets[event["result_set"]["search_id"]] = event["result_set"]
        elif event["type"] == "booking_draft":
            booking_drafts[event["draft"]["draft_id"]] = event["draft"]
        if forward is not None:
            await forward(event)

    kwargs = {"booking_action": chat_message.booking_action} if chat_message.booking_action else {}
    response = await process_user_message(session_data, chat_message.message, emit=emit, **kwargs)
    history = {"steps": list(steps.values()), "result_sets": list(result_sets.values()),
               "booking_drafts": list(booking_drafts.values())}
    await asyncio.to_thread(update_user_chat_history, session_data["session_id"], chat_message.message, response, **history)
    return {"response": response, **{key: history[key] for key in ("result_sets", "booking_drafts") if history[key]}}


@app.post("/chat")
async def chat(chat_message: ChatMessage, session_data: dict = Depends(get_session_data)):
    """返回聊天回复及本轮生成的候选和草稿。"""
    try:
        return JSONResponse(content=await process_chat_turn(session_data, chat_message))
    except Exception as e:
        print(f"Error processing chat message: {e}")
        return JSONResponse(content={"error": "An unexpected error occurred. Please try again later."}, status_code=500)

_chat_stream_tasks = set()


@app.post("/chat/stream")
async def chat_stream(chat_message: ChatMessage, session_data: dict = Depends(get_session_data)):
    """实时发送本轮正文和处理流程，保存历史后才发送完成事件。"""
    queue = asyncio.Queue()

    async def process():
        try:
            result = await process_chat_turn(session_data, chat_message, queue.put)
            await queue.put({"type": "done", "response": result["response"]})
        except Exception:
            await queue.put({"type": "error", "message": "处理请求时出现异常，请刷新会话和订单核对结果。"})
        finally:
            await queue.put(None)

    # 浏览器断开后仍保存业务结果，避免取消或重复执行已经开始的操作。
    task = asyncio.create_task(process())
    _chat_stream_tasks.add(task)
    task.add_done_callback(_chat_stream_tasks.discard)

    async def events():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
    })


# HITL (Human-in-the-Loop) endpoints

@app.get("/pending-action")
async def get_pending_action_endpoint(session_data: dict = Depends(get_session_data)):
    """Check if there is a pending action requiring user approval."""
    if not approvals_enabled():
        return JSONResponse(content={"enabled": False, "pending_action": None, "message": "当前未启用审批功能。"})

    try:
        pending_action = get_pending_action(session_data["session_id"])
        if pending_action:
            return JSONResponse(content={"pending_action": build_public_pending_action(pending_action)})
        else:
            return JSONResponse(content={"pending_action": None})
    except Exception as e:
        print(f"Error checking pending action: {e}")
        return JSONResponse(content={"error": "An unexpected error occurred. Please try again later."}, status_code=500)


@app.post("/pending-action/booking-dates")
async def update_pending_booking_dates(
    payload: ApprovalBookingDatesPayload,
    session_data: dict = Depends(get_session_data),
):
    """修改酒店或租车待审批日期，并按新参数重发飞书审批。"""
    if not approvals_enabled():
        raise HTTPException(409, "当前未启用审批功能。")
    if payload.end_date <= payload.start_date:
        raise HTTPException(422, "结束日期必须晚于开始日期。")
    from backend.app.db.session_lock import SessionBusyError, session_lock
    from backend.app.db.user_data_manager import add_operation_log
    try:
        async with session_lock(session_data["session_id"]):
            record = get_pending_action_record(session_data["session_id"])
            if not record:
                raise HTTPException(409, "当前没有待审批操作。")
            if payload.request_id and payload.request_id != record["action"].get("request_id"):
                raise HTTPException(409, "待审批内容已更新，请刷新后再修改日期。")
            action = dict(record["action"])
            if action.get("booking_snapshots"):
                raise HTTPException(409, "外部报价与预订条件绑定，请先拒绝当前审批，重新查询修改后的报价再提交。")
            calls = list(action.get("tool_calls") or [])
            if payload.tool_index >= len(calls):
                raise HTTPException(422, "待审批项目不存在。")
            call = dict(calls[payload.tool_index])
            args = dict(call.get("args") or {})
            tool_name = call.get("name")
            if tool_name == "book_hotel":
                args.update(checkin_date=payload.start_date.isoformat(), checkout_date=payload.end_date.isoformat())
            elif tool_name == "book_car_rental":
                args.update(start_date=payload.start_date.isoformat(), end_date=payload.end_date.isoformat())
            else:
                raise HTTPException(422, "航班时间固定，当前操作不可修改日期。")
            call["args"] = args
            calls[payload.tool_index] = call
            action["tool_calls"] = calls
            public_action = build_public_pending_action(action)
            snapshot = None
            if action.get("graph_node"):
                from backend.app.services.chat_service import graph_config, sensitive_node
                from backend.app.agents.graph import multi_agentic_graph
                config = graph_config(session_data)
                snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
                messages = snapshot.values.get("messages", [])
                actual_calls = getattr(messages[-1], "tool_calls", []) if messages else []
                checkpoint_id = (getattr(snapshot, "config", {}) or {}).get("configurable", {}).get("checkpoint_id")
                if (sensitive_node(snapshot) != action["graph_node"] or actual_calls != record["action"].get("tool_calls")
                        or action.get("checkpoint_id") and checkpoint_id != action["checkpoint_id"]):
                    raise HTTPException(409, "待审批操作已变化，请刷新后重试。")
            action["request_id"] = uuid.uuid4().hex
            action["approval_revision"] = int(action.get("approval_revision") or 0) + 1
            old_instance = record.get("external_instance_code")
            if old_instance:
                try:
                    await cancel_approval_instance(old_instance, get_settings().FEISHU_APPLICANT_USER_ID)
                except FeishuApprovalError as error:
                    raise HTTPException(502, f"旧飞书审批撤销失败：{error}") from error
            if snapshot is not None:
                # 修改模型发起的工具调用，下一步仍需停在敏感工具节点等待审批。
                updated_message = messages[-1].copy(update={"tool_calls": calls})
                await asyncio.to_thread(multi_agentic_graph.update_state, config, {"messages": [updated_message]},
                                        as_node=action["graph_node"].removesuffix("_sensitive_tools"))
                updated_snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
                action["checkpoint_id"] = (getattr(updated_snapshot, "config", {}) or {}).get("configurable", {}).get("checkpoint_id")
            action_id = record["id"]
            if update_pending_action(session_data["session_id"], action) is None:
                raise HTTPException(409, "待审批操作已失效，请刷新后重试。")
            instance_code = None
            warning = None
            try:
                instance_code = await create_approval_instance(action_id, action)
            except FeishuApprovalError as error:
                warning = f"日期已保存，但新的飞书审批创建失败：{error}。可在本页面核对后处理。"
                add_operation_log(session_data["session_id"], {"type": "error", "title": "飞书审批重建失败", "content": str(error)})
            add_operation_log(session_data["session_id"], {
                "type": "system_message", "title": "待审批日期已更新",
                "content": f"{payload.start_date.isoformat()} 至 {payload.end_date.isoformat()}，请重新核对审批内容。",
            })
            return JSONResponse(content={
                "pending_action": {**public_action, **action},
                "feishu_instance_code": instance_code,
                "warning": warning,
            })
    except SessionBusyError as error:
        raise HTTPException(409, str(error)) from error


@app.post("/approve-action")
async def approve_action(request: Request, session_data: dict = Depends(get_session_data)):
    """Approve a pending action."""
    if not approvals_enabled():
        return JSONResponse(content={"enabled": False, "response": "当前版本未启用审批功能。"})

    try:
        # Process the user's approval decision
        from backend.app.services.chat_service import process_user_decision
        ai_response = await process_user_decision(session_data, "approve", summarize=False)

        # Update the user's chat history
        update_user_chat_history(session_data["session_id"], "[User approved action]", ai_response)

        # 同步返回最新审批状态，页面无需等待额外刷新才能移除已处理的操作。
        pending_action = get_pending_action(session_data["session_id"])
        return JSONResponse(content={"response": ai_response, "pending_action":
            build_public_pending_action(pending_action) if pending_action else None})

    except Exception as e:
        # Log the error for debugging
        print(f"Error processing approval: {e}")
        # Return a user-friendly error message
        return JSONResponse(content={"error": "An unexpected error occurred. Please try again later."}, status_code=500)


@app.post("/reject-action")
async def reject_action(request: Request, session_data: dict = Depends(get_session_data)):
    """Reject a pending action."""
    if not approvals_enabled():
        return JSONResponse(content={"enabled": False, "response": "当前版本未启用审批功能。"})

    try:
        # Process the user's rejection decision
        from backend.app.services.chat_service import process_user_decision
        ai_response = await process_user_decision(session_data, "reject", summarize=False)

        # Update the user's chat history
        update_user_chat_history(session_data["session_id"], "[User rejected action]", ai_response)

        # 拒绝操作同样立即同步审批状态。
        pending_action = get_pending_action(session_data["session_id"])
        return JSONResponse(content={"response": ai_response, "pending_action":
            build_public_pending_action(pending_action) if pending_action else None})

    except Exception as e:
        # Log the error for debugging
        print(f"Error processing rejection: {e}")
        # Return a user-friendly error message
        return JSONResponse(content={"error": "An unexpected error occurred. Please try again later."}, status_code=500)

@app.get("/operation-log")
async def get_operation_log_endpoint(session_data: dict = Depends(get_session_data)):
    """Get the operation log for the current session."""
    try:
        # Get only the most recent 20 log entries to reduce data transfer
        operation_log = get_operation_log(session_data["session_id"], limit=20)
        return JSONResponse(content={"operation_log": operation_log})
    except Exception as e:
        print(f"Error retrieving operation log: {e}")
        return JSONResponse(content={"error": "An unexpected error occurred. Please try again later."}, status_code=500)


@app.get("/orders")
async def get_orders_endpoint(
    status: int | None = Query(None, ge=1, le=5),
    order_type: Literal["flight", "train", "hotel", "car"] | None = None,
    page: int = 1,
    page_size: int = 10,
    current_user: dict = Depends(get_current_user),
):
    """返回当前登录用户筛选和分页后的订单列表。"""
    result = query_user_orders(
        current_user["id"],
        status=status,
        order_type=order_type,
        page=page,
        page_size=page_size,
    )
    return JSONResponse(content={"orders": result["items"], "pagination": {
        "total": result["total"],
        "page": result["page"],
        "page_size": result["page_size"],
    }})


@app.get("/orders/{order_id}")
async def get_order_detail_endpoint(
    order_id: int,
    current_user: dict = Depends(get_current_user),
):
    """返回当前登录用户的订单详情。"""
    try:
        order = get_order_detail(current_user["id"], order_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return JSONResponse(content={"order": order})


@app.post("/orders/{order_id}/cancel-request")
async def request_order_cancellation(
    order_id: int,
    session_data: dict = Depends(get_session_data),
):
    """为订单取消创建待审批动作。"""
    try:
        order = get_order_detail(session_data["user"]["id"], order_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    if order["status"] not in (1, 2, 3):
        raise HTTPException(status_code=400, detail="当前订单状态不可申请取消。")
    tool_names = {
        "train": "cancel_train",
        "flight": "cancel_ticket",
        "hotel": "cancel_hotel",
        "car": "cancel_car_rental",
    }
    action = {
        "tool_calls": [{
            "id": f"order-cancel-{uuid.uuid4().hex}",
            "name": tool_names[order["order_type"]],
            "args": {"order_id": order_id},
        }],
        "timestamp": datetime.now().timestamp(),
    }
    return JSONResponse(content=await create_pending_approval(session_data["session_id"], action))


@app.post("/orders/{order_id}/update-request")
async def request_order_update(
    order_id: int,
    payload: OrderUpdatePayload,
    session_data: dict = Depends(get_session_data),
):
    """为订单改期或改签创建待审批动作。"""
    async with pending_approval_lock(session_data["session_id"]):
        action = await prepare_order_update_action(order_id, payload, session_data)
        return JSONResponse(content=await _create_pending_approval(session_data["session_id"], action))


async def prepare_order_update_action(order_id, payload, session_data):
    try:
        order = get_order_detail(session_data["user"]["id"], order_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    order_type = order["order_type"]
    if order["status"] != 3:
        raise HTTPException(status_code=400, detail="只有已确认订单可以申请修改。")
    if order_type in {'flight', 'train', 'hotel'}:
        from backend.app.services.travel_actions import prepare_order_change
        from backend.app.services.travel_selection import booking_tool_call
        from backend.app.services.chat_service import graph_config, multi_agentic_graph
        config = graph_config(session_data)
        state = await asyncio.to_thread(multi_agentic_graph.get_state, config)
        try:
            draft, _ = await prepare_order_change(order, payload, state.values, config)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        if draft:
            call = booking_tool_call(draft)
            call['name'] = {'flight': 'update_ticket_to_new_flight', 'train': 'update_train', 'hotel': 'update_hotel'}[order_type]
            args = call['args']
            if order_type in {'flight', 'train'}:
                args['new_' + order_type + '_id'] = args.pop(order_type + '_id')
            else:
                args.pop('hotel_id')
            args['order_id'] = order_id
            return {'tool_calls': [call], 'timestamp': datetime.now().timestamp(),
                    'booking_snapshots': {call['id']: draft['booking_snapshot']}}
    if order_type == "flight":
        if payload.new_flight_id is None:
            raise HTTPException(status_code=400, detail="航班改签需要 new_flight_id。")
        tool_name = "update_ticket_to_new_flight"
        args = {"order_id": order_id, "new_flight_id": payload.new_flight_id}
        if payload.passengers is not None:
            args['passengers'] = payload.passengers
    elif order_type == "train":
        if payload.new_train_id is None:
            raise HTTPException(400, "火车改签需要 new_train_id。")
        tool_name = 'update_train'
        args = {'order_id': order_id, 'new_train_id': payload.new_train_id}
        if payload.passengers is not None:
            args['passengers'] = payload.passengers
    elif order_type == "hotel":
        if payload.start_date is None or payload.end_date is None:
            raise HTTPException(status_code=400, detail="酒店修改需要入住和退房日期。")
        tool_name = "update_hotel"
        args = {
            "order_id": order_id,
            "checkin_date": payload.start_date.isoformat(),
            "checkout_date": payload.end_date.isoformat(),
        }
        args.update({key: getattr(payload, key) for key in ('room_count', 'adult_count', 'child_count', 'guest_names')
                     if getattr(payload, key) is not None})
    elif order_type == "car":
        if payload.start_date is None or payload.end_date is None:
            raise HTTPException(status_code=400, detail="租车修改需要取车和还车日期。")
        tool_name = "update_car_rental"
        args = {
            "order_id": order_id,
            "start_date": payload.start_date.isoformat(),
            "end_date": payload.end_date.isoformat(),
        }
    else:
        raise HTTPException(status_code=400, detail="当前不支持该订单类型。")

    return {
        "tool_calls": [{
            "id": f"order-update-{uuid.uuid4().hex}",
            "name": tool_name,
            "args": args,
        }],
        "timestamp": datetime.now().timestamp(),
    }


@app.post("/orders/{order_id}/retry-request")
async def request_order_retry(
    order_id: int,
    session_data: dict = Depends(get_session_data),
):
    """拒绝当前数据库不支持的供应商重试。"""
    try:
        order = get_order_detail(session_data["user"]["id"], order_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    if order["status"] != 5:
        raise HTTPException(status_code=400, detail="只有失败订单可以重试。")
    raise HTTPException(status_code=400, detail="当前未配置供应商下单能力，暂不支持重试。")


@app.get("/feishu/config-status")
async def get_feishu_config_status(current_user: dict = Depends(get_current_user)):
    """返回飞书审批配置状态，不暴露任何密钥。"""
    return JSONResponse(content=await check_feishu_readiness())


@app.post("/feishu/events")
async def receive_feishu_event(request: Request):
    """接收飞书审批回调和 URL 校验请求。"""
    payload = await request.json()
    token = payload.get("token") or (payload.get("header") or {}).get("token")
    if settings.FEISHU_VERIFICATION_TOKEN and token != settings.FEISHU_VERIFICATION_TOKEN:
        raise HTTPException(status_code=403, detail="飞书回调校验失败。")
    if payload.get("challenge"):
        return JSONResponse(content={"challenge": payload["challenge"]})

    event = payload.get("event") or {}
    instance_code = event.get("instance_code") or event.get("approval_instance_code")
    external_status = event.get("status")
    if not instance_code or not external_status:
        return JSONResponse(content={"success": True, "ignored": True})
    try:
        result = await apply_feishu_status(instance_code, external_status)
    except FeishuEventMappingError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return JSONResponse(content={"success": True, "response": result})


@app.post("/feishu/approvals/{instance_code}/sync")
async def sync_feishu_approval(
    instance_code: str,
    current_user: dict = Depends(get_current_user),
):
    """主动查询飞书审批状态，便于本地开发环境完成闭环。"""
    try:
        instance = await get_approval_instance(instance_code)
    except FeishuApprovalError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    external_status = instance.get("status")
    if not external_status:
        raise HTTPException(status_code=502, detail="飞书没有返回审批状态。")
    try:
        result = await apply_feishu_status(instance_code, external_status)
    except FeishuEventMappingError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return JSONResponse(content={"status": external_status, "response": result})
