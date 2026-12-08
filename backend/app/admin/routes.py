import time
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from backend.app.admin import knowledge, products
from backend.app.admin.catalog import WRITE_TOOLS, builtin_tools
from backend.app.admin.connections import check_mcp, check_setting, mcp_rpc
from backend.app.admin.orders import OrderEdit, manage_order
from backend.app.admin.schemas import AgentConfig, Knowledge, Mcp, Search, Setting, ToolConfig, ToolTest, UserUpdate
from backend.app.admin.storage import audit, get_resource, paginate, resource_list, save_resource
from backend.app.core.auth_manager import get_user_from_token
from backend.app.db.database import get_connection
from backend.app.services.order_service import get_order_detail
from backend.app.core.agent_policy import PRIMARY_READ_TOOLS, agent_tool_allowed


def require_admin(request: Request):
    user = get_user_from_token(request.cookies.get("auth_token"))
    if not user:
        raise HTTPException(401, "请先登录。")
    if user.get("roles") != 1:
        raise HTTPException(403, "需要管理员权限。")
    return user


router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/me")
def current_admin(user=Depends(require_admin)):
    return {"user": user}


@router.get("/overview")
def overview():
    with get_connection(rows_as_dict=True) as conn:
        counts = {name: conn.execute(f"SELECT count(*) AS count FROM {name}").fetchone()["count"]
                  for name in ("users", "orders", "knowledge_doc")}
        counts.update({row["resource_type"]: row["count"] for row in conn.execute(
            "SELECT resource_type,count(*) FROM config_resources GROUP BY resource_type").fetchall()})
    return {"counts": counts}


def verify_ids(resource_type, ids):
    if len(ids) != len(set(ids)):
        raise HTTPException(400, "绑定 ID 不能重复。")
    available = {item["id"] for item in resource_list(resource_type)}
    if any(item not in available for item in ids):
        raise HTTPException(400, "绑定对象不存在，请刷新目录。")


def validate_resource(resource_type, data, previous=None):
    models = {"knowledge": Knowledge, "mcp": Mcp, "tools": ToolConfig, "agents": AgentConfig, "settings": Setting}
    fields = models[resource_type].model_fields
    merged = {key: value for key, value in (previous or {}).items() if key in fields}
    unknown = set(data) - set(fields)
    if unknown:
        raise HTTPException(422, "包含不可修改的字段：" + ", ".join(sorted(unknown)))
    merged.update({key: value for key, value in data.items()
                   if key not in ("api_key", "app_secret", "credential", "secret") or value})
    try:
        item = models[resource_type].model_validate(merged).model_dump(mode="json")
    except ValidationError as error:
        raise HTTPException(422, [{"loc": list(issue["loc"]), "msg": issue["msg"]} for issue in error.errors()]) from error
    if "name" in item:
        item["name"] = item["name"].strip()
        if not item["name"]:
            raise HTTPException(422, "名称不能为空。")
    if resource_type in ("knowledge", "tools"):
        verify_ids("agents", item["agent_ids"])
    if resource_type == "tools":
        if any(not agent_tool_allowed(agent_id, previous["id"]) for agent_id in item["agent_ids"]):
            raise HTTPException(400, "工具绑定超出助手职责范围，主助手仅支持 FAQ、订单和待审批只读查询。")
        if item["input_schema"].get("type", "object") != "object":
            raise HTTPException(422, "工具参数 Schema 必须为 object。")
        if previous.get("source") == "builtin" and item["input_schema"] != previous["input_schema"]:
            raise HTTPException(400, "内置工具参数由函数定义，不能通过管理页面变更。")
        if previous["id"] in WRITE_TOOLS and item["approval_policy"] != "always":
            raise HTTPException(400, "订单写入工具必须始终审批。")
        if previous["id"] in PRIMARY_READ_TOOLS and item["approval_policy"] != "never":
            raise HTTPException(400, "FAQ、订单和待审批查询为只读工具，不应触发审批。")
    if resource_type == "agents":
        verify_ids("knowledge", item["knowledge_base_ids"])
        verify_ids("tools", item["tool_ids"])
        if any(not agent_tool_allowed(previous["id"], tool_id) for tool_id in item["tool_ids"]):
            raise HTTPException(400, "工具绑定超出当前助手职责范围，旅游资料检索和业务操作请绑定子助手。")
        model = get_resource("settings", item["model_id"])
        if model.get("kind") != "model":
            raise HTTPException(400, "请选择模型服务。")
        from langchain_core.prompts import ChatPromptTemplate
        try:
            template = ChatPromptTemplate.from_messages([("system", item["prompt"]), ("placeholder", "{messages}")])
            if set(template.input_variables) - {"user_info", "time", "messages"}:
                raise ValueError("unsupported variable")
        except ValueError as error:
            raise HTTPException(400, "提示词变量仅支持 user_info、time 和 messages；普通大括号请写成双大括号。") from error
    if resource_type == "settings":
        if item["kind"] == "model" and (not item["base_url"] or not item["model"].strip()):
            raise HTTPException(422, "模型服务需要地址和模型名称。")
        if item["kind"] == "feishu" and item["enabled"] and not all(item.get(key) for key in
                ("app_id", "app_secret", "approval_code", "applicant_user_id", "form_field_id")):
            raise HTTPException(422, "启用飞书审批前请填写全部应用与审批字段。")
    if resource_type == "mcp" and item["auth_type"] != "none" and not item["credential"]:
        raise HTTPException(422, "请选择鉴权凭据。")
    return item


def sync_bindings(resource_type, resource_id, item):
    # 双向绑定在同一事务维护，两个管理入口读取同一组关系。
    with get_connection(rows_as_dict=True) as conn:
        if resource_type in ("knowledge", "tools"):
            field = "knowledge_base_ids" if resource_type == "knowledge" else "tool_ids"
            for row in conn.execute("SELECT id,data FROM config_resources WHERE resource_type='agents' FOR UPDATE").fetchall():
                ids = [value for value in row["data"].get(field, []) if value != resource_id]
                if row["id"] in item["agent_ids"]:
                    ids.append(resource_id)
                conn.execute("UPDATE config_resources SET data=jsonb_set(data,%s,%s) WHERE id=%s", ([field], Jsonb(ids), row["id"]))
        elif resource_type == "agents":
            for target_type, field in (("knowledge", "knowledge_base_ids"), ("tools", "tool_ids")):
                for row in conn.execute("SELECT id,data FROM config_resources WHERE resource_type=%s FOR UPDATE", (target_type,)).fetchall():
                    ids = [value for value in row["data"].get("agent_ids", []) if value != resource_id]
                    if row["id"] in item[field]:
                        ids.append(resource_id)
                    conn.execute("UPDATE config_resources SET data=jsonb_set(data,'{agent_ids}',%s) WHERE id=%s", (Jsonb(ids), row["id"]))


@router.get("/users")
def list_users(q: str = "", status: int | None = None, role: int | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("""SELECT id,username,status,roles,created_time FROM users
            WHERE username ILIKE %s AND (%s::smallint IS NULL OR status=%s)
            AND (%s::smallint IS NULL OR roles=%s) ORDER BY id DESC""", (f"%{q}%", status, status, role, role)).fetchall()
    return paginate(rows, page, page_size)


@router.get("/users/{user_id}")
def user_detail(user_id: int):
    with get_connection(rows_as_dict=True) as conn:
        user = conn.execute("SELECT id,username,status,roles,created_time FROM users WHERE id=%s", (user_id,)).fetchone()
        if not user:
            raise HTTPException(404, "用户不存在。")
    return {"item": user, "orders": list_orders(user_id=user_id, page=1, page_size=100)["items"]}


@router.put("/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, actor=Depends(require_admin)):
    if user_id == actor["id"] and (payload.status == 2 or (payload.roles is not None and payload.roles != 1)):
        raise HTTPException(400, "不能停用当前管理员或移除自身管理员权限。")
    with get_connection(rows_as_dict=True) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(724191)")
        before = conn.execute("SELECT id,username,status,roles,created_time FROM users WHERE id=%s FOR UPDATE", (user_id,)).fetchone()
        if not before:
            raise HTTPException(404, "用户不存在。")
        status = payload.status or before["status"]
        roles = payload.roles if payload.roles is not None else before["roles"]
        conn.execute("UPDATE users SET status=%s,roles=%s WHERE id=%s", (status, roles, user_id))
        after = {**before, "status": status, "roles": roles}
        audit(conn, actor["id"], "update_user", "users", user_id, before=before, after=after, summary=payload.reason)
    return {"item": after}


@router.get("/orders")
def list_orders(q: str = "", user_id: int | None = None, order_type: str = "", status: int | None = None,
                date_from: date | None = None, date_to: date | None = None,
                page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "起始日期不能晚于结束日期。")
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("""SELECT o.*,u.username FROM orders o JOIN users u ON u.id=o.user_id
            WHERE (o.order_no ILIKE %s OR o.id::text=%s) AND (%s::bigint IS NULL OR o.user_id=%s)
            AND (%s='' OR o.order_type=%s) AND (%s::smallint IS NULL OR o.status=%s)
            AND (%s::date IS NULL OR o.created_time >= %s::date AT TIME ZONE 'Asia/Shanghai')
            AND (%s::date IS NULL OR o.created_time < (%s::date + 1) AT TIME ZONE 'Asia/Shanghai')
            ORDER BY o.created_time DESC,o.id DESC""",
            (f"%{q}%", q, user_id, user_id, order_type, order_type, status, status, date_from, date_from, date_to, date_to)).fetchall()
    return paginate(rows, page, page_size)


def order_owner(order_id):
    with get_connection(rows_as_dict=True) as conn:
        owner = conn.execute("""SELECT u.id,u.username,u.status,u.roles,u.created_time FROM users u
            JOIN orders o ON o.user_id=u.id WHERE o.id=%s""", (order_id,)).fetchone()
    if not owner:
        raise HTTPException(404, "订单不存在。")
    owner["created_time"] = owner["created_time"].isoformat()
    owner["passenger_id"] = f"user-{owner['id']}"
    return owner


@router.get("/orders/{order_id}")
def order_detail(order_id: int):
    owner = order_owner(order_id)
    item = get_order_detail(owner["id"], order_id)
    with get_connection(rows_as_dict=True) as conn:
        actions = conn.execute("""SELECT p.id,p.status,p.decision,p.action,p.external_status,p.created_time
            FROM pending_actions p JOIN user_sessions s ON s.session_id=p.session_id WHERE s.user_id=%s
            AND EXISTS (SELECT 1 FROM jsonb_array_elements(p.action->'tool_calls') call
                        WHERE call->'args'->>'order_id'=%s) ORDER BY p.id DESC""", (owner["id"], str(order_id))).fetchall()
    return {"item": {**item, "user": owner, "change_requests": actions}}


@router.put("/orders/{order_id}")
def update_order(order_id: int, payload: OrderEdit, actor=Depends(require_admin)):
    return {"item": manage_order(order_id, actor["id"], payload)}


@router.post("/orders/{order_id}/cancel")
def cancel_admin_order(order_id: int, actor=Depends(require_admin)):
    return {"item": manage_order(order_id, actor["id"])}


@router.post("/orders/{order_id}/{operation}-request")
async def order_request(order_id: int, operation: str, request: Request, actor=Depends(require_admin)):
    with get_connection() as conn:
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(hashtext(%s))", (f"admin-order:{order_id}",)).fetchone()[0]
        if not locked:
            raise HTTPException(409, "该订单正在创建审批，请勿重复提交。")
        return await create_order_request(order_id, operation, request, actor)


async def create_order_request(order_id, operation, request, actor):
    from backend.app.api.main import build_session_data, request_order_cancellation, request_order_retry, request_order_update
    from backend.app.db.user_data_manager import get_pending_action
    from backend.app.schemas.api import OrderUpdatePayload
    if operation not in ("cancel", "update", "retry"):
        raise HTTPException(404, "不支持的订单操作。")
    owner = order_owner(order_id)
    item = get_order_detail(owner["id"], order_id)
    if operation == "cancel" and item["status"] not in (1, 2, 3):
        raise HTTPException(400, "当前订单状态不可取消。")
    if operation == "update" and item["status"] != 3:
        raise HTTPException(400, "只有已确认的订单可以变更。")
    if operation == "retry" and item["status"] != 5:
        raise HTTPException(400, "只有失败订单可以重试。")
    # 单独的订单审批会话归属原用户，避免覆盖其正在进行的聊天审批。
    session_id = f"admin-order-{order_id}"
    session = build_session_data(session_id, owner)
    if get_pending_action(session_id):
        raise HTTPException(409, "该订单已有待处理审批，请先完成现有审批。")
    if operation == "update":
        try:
            payload = OrderUpdatePayload.model_validate(await request.json())
        except (ValidationError, ValueError) as error:
            raise HTTPException(422, "订单变更参数无效。") from error
        if payload.new_flight_id is not None and payload.new_flight_id <= 0:
            raise HTTPException(422, "新航班 ID 必须为正整数。")
        if payload.start_date and payload.end_date and payload.end_date <= payload.start_date:
            raise HTTPException(422, "结束日期必须晚于开始日期。")
        if payload.participant_count < 1:
            raise HTTPException(422, "参与人数必须大于 0。")
        response = await request_order_update(order_id, payload, session)
    else:
        handler = request_order_cancellation if operation == "cancel" else request_order_retry
        response = await handler(order_id, session)
    with get_connection() as conn:
        audit(conn, actor["id"], f"{operation}_request", "orders", order_id, category="order", after={"session_id": session_id})
    return response


@router.get("/audit")
def list_audit(actor_id: int | None = None, category: str = "", target_type: str = "", target_id: str = "", result: str = "",
               date_from: date | None = None, date_to: date | None = None,
               q: str = Query("", max_length=200),
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "开始日期不能晚于结束日期。")
    # date 必须先转为无时区的 timestamp，再按北京时间换算为实际时刻。
    where = """a.log_type='audit'
        AND (%s::bigint IS NULL OR a.actor_id=%s) AND (%s='' OR a.details->>'category'=%s)
        AND (%s='' OR a.target_type=%s) AND (%s='' OR a.target_id=%s) AND (%s='' OR a.result=%s)
        AND (%s::date IS NULL OR a.created_time >= (%s::date::timestamp AT TIME ZONE 'Asia/Shanghai'))
        AND (%s::date IS NULL OR a.created_time < ((%s::date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai'))
        AND (%s='' OR concat_ws(' ',a.title,a.action,a.target_id,a.actor_id::text,u.username,
            a.details->>'actor_name',a.details->>'attempted_account',a.details->>'error',a.details->>'error_message',
            a.details->>'parameters',a.details->>'assistant_ids',a.details->>'tool_calls',a.session_id,a.request_id) ILIKE %s)"""
    keyword = q.strip()
    params = (actor_id, actor_id, category, category, target_type, target_type, target_id, target_id,
              result, result, date_from, date_from, date_to, date_to, keyword, "%" + keyword + "%")
    source = "FROM operation_log a LEFT JOIN users u ON u.id=a.actor_id WHERE " + where
    with get_connection(rows_as_dict=True) as conn:
        summary = conn.execute("""SELECT count(*) AS total, count(*) FILTER (WHERE a.result='success') AS success,
            count(*) FILTER (WHERE a.result='failed') AS failed """ + source, params).fetchone()
        rows = conn.execute("SELECT a.*,COALESCE(NULLIF(a.details->>'actor_name',''),u.username) AS actor_name " + source +
                            " ORDER BY a.created_time DESC,a.id DESC LIMIT %s OFFSET %s",
                            (*params, page_size, (page - 1) * page_size)).fetchall()
    return {"items": rows, "pagination": {"total": summary["total"], "page": page, "page_size": page_size}, "summary": summary}


@router.get("/audit/{event_id}")
def audit_detail(event_id: int):
    with get_connection(rows_as_dict=True) as conn:
        row = conn.execute("""SELECT a.*,COALESCE(NULLIF(a.details->>'actor_name',''),u.username) AS actor_name
            FROM operation_log a LEFT JOIN users u ON u.id=a.actor_id WHERE a.id=%s AND a.log_type='audit'""",
                           (event_id,)).fetchone()
    if not row:
        raise HTTPException(404, "审计事件不存在。")
    return {"item": row}


@router.get("/knowledge/{knowledge_id}/documents")
def documents(knowledge_id: str):
    return {"items": knowledge.document_rows(knowledge_id)}


@router.post("/products/import", summary="预校验或批量导入产品 Excel", openapi_extra={
    "requestBody": {"required": True, "content": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {"schema": {"type": "string", "format": "binary"}}
    }}
})
async def import_products(request: Request, filename: str = Query(min_length=1, max_length=255),
                          dry_run: bool = Query(default=True, description="默认只预校验；设为 false 后整批事务入库。"), actor=Depends(require_admin)):
    source = bytearray()
    async for chunk in request.stream():
        source.extend(chunk)
        if len(source) > products.MAX_UPLOAD:
            raise HTTPException(413, "文件不能超过 20 MB。")
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(products.import_products, filename, bytes(source), actor["id"], dry_run)


@router.post("/knowledge/{knowledge_id}/documents")
async def upload(knowledge_id: str, request: Request, filename: str = Query(min_length=1, max_length=255),
                 city: str = Query(min_length=1, max_length=100), actor=Depends(require_admin)):
    source = bytearray()
    async for chunk in request.stream():
        source.extend(chunk)
        if len(source) > knowledge.MAX_UPLOAD:
            raise HTTPException(413, "文件不能超过 20 MB。")
    from starlette.concurrency import run_in_threadpool
    return {"item": await run_in_threadpool(knowledge.upload_document, knowledge_id, filename, bytes(source), actor["id"], city)}


@router.post("/knowledge/{knowledge_id}/rebuild")
def rebuild_knowledge(knowledge_id: str, actor=Depends(require_admin)):
    return knowledge.rebuild_knowledge(knowledge_id, actor["id"])


@router.post("/documents/{document_id}/retry")
def retry_document(document_id: str, city: str | None = Query(default=None, min_length=1, max_length=100), actor=Depends(require_admin)):
    return {"item": knowledge.index_document(document_id, actor["id"], city)}


@router.get("/documents/{document_id}")
def document_detail(document_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    return knowledge.document_detail(document_id, page, page_size)


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, actor=Depends(require_admin)):
    knowledge.delete_document(document_id, actor["id"])
    return {"success": True}


@router.post("/knowledge/{knowledge_id}/search")
def search(knowledge_id: str, payload: Search):
    get_resource("knowledge", knowledge_id)
    return {"items": knowledge.search_chunks([knowledge_id], payload.query, payload.top_k, payload.city), "index_type": "qdrant"}


@router.post("/mcp/{connection_id}/{operation}")
async def mcp_operation(connection_id: str, operation: str, actor=Depends(require_admin)):
    if operation not in ("test", "discover", "sync"):
        raise HTTPException(404, "MCP 操作不存在。")
    return await check_mcp(connection_id, actor["id"], sync=operation == "sync")


@router.post("/settings/{setting_id}/test")
async def setting_test(setting_id: str, actor=Depends(require_admin)):
    return await check_setting(setting_id, actor["id"])


@router.get("/tools/{tool_id}/logs")
def tool_logs(tool_id: str):
    get_resource("tools", tool_id)
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute("SELECT * FROM operation_log WHERE target_type='tools' AND target_id=%s ORDER BY id DESC LIMIT 100", (tool_id,)).fetchall()
    return {"items": rows}


@router.post("/tools/{tool_id}/test")
async def tool_test(tool_id: str, payload: ToolTest, actor=Depends(require_admin)):
    tool = get_resource("tools", tool_id, private=True)
    if not tool["enabled"]:
        raise HTTPException(400, "工具已停用。")
    if tool_id in WRITE_TOOLS or tool["approval_policy"] != "never":
        return {"executed": False, "approval_required": True, "message": "该工具需要审批，请通过业务流程发起操作。"}
    started = time.monotonic()
    try:
        if tool["source"] == "builtin":
            target = builtin_tools()[tool_id]
            schema = target.get_input_schema()
            schema.model_validate(payload.arguments) if hasattr(schema, "model_validate") else schema.parse_obj(payload.arguments)
            from starlette.concurrency import run_in_threadpool
            output = await run_in_threadpool(target.invoke, payload.arguments,
                {"configurable": {"user_id": actor["id"], "passenger_id": f"user-{actor['id']}", "thread_id": f"admin-test-{actor['id']}"}})
        else:
            connection = get_resource("mcp", tool["mcp_id"], private=True)
            if not connection["enabled"]:
                raise ValueError("MCP 服务已停用。")
            output = await mcp_rpc(connection, "tools/call", {"name": tool["name"], "arguments": payload.arguments})
        result = {"executed": True, "success": True, "output": output, "duration_ms": round((time.monotonic() - started) * 1000)}
    except Exception as error:
        result = {"executed": True, "success": False, "error_message": str(error) if isinstance(error, ValueError)
                  else f"工具调用失败（{type(error).__name__}）。"}
    with get_connection() as conn:
        audit(conn, actor["id"], "test_tool", "tools", tool_id, category="configuration" if result["success"] else "tool_error",
              result="success" if result["success"] else "failed", details={key: value for key, value in result.items() if key != "output"})
    return result


# 固定业务路由先注册，资源路由只允许已知管理类型。
RESOURCE_TYPES = {"knowledge", "tools", "mcp", "agents", "settings"}


def check_type(resource_type):
    if resource_type not in RESOURCE_TYPES:
        raise HTTPException(404, "管理模块不存在。")


@router.get("/{resource_type}")
def list_resources(resource_type: str, q: str = "", status: str = "", enabled: bool | None = None,
                   source: str = "", category: str = "", kind: str = "",
                   page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    check_type(resource_type)
    items = [item for item in resource_list(resource_type) if q.lower() in (item.get("name", "") + item.get("description", "")).lower()
             and (not status or item.get("status") == status) and (enabled is None or item.get("enabled") == enabled)
             and (not source or item.get("source") == source) and (not category or item.get("category") == category)
             and (not kind or item.get("kind") == kind)]
    if resource_type == "knowledge":
        with get_connection(rows_as_dict=True) as conn:
            counts = {row["knowledge_id"]: row["count"] for row in conn.execute(
                "SELECT knowledge_id,count(*) FROM knowledge_doc GROUP BY knowledge_id").fetchall()}
        items = [{**item, "document_count": counts.get(item["id"], 0)} for item in items]
    return paginate(items, page, page_size)


@router.get("/{resource_type}/{resource_id}")
def resource_detail(resource_type: str, resource_id: str):
    check_type(resource_type)
    return {"item": knowledge.knowledge_detail(resource_id) if resource_type == "knowledge" else get_resource(resource_type, resource_id)}


@router.post("/{resource_type}")
def create_resource(resource_type: str, payload: dict, actor=Depends(require_admin)):
    check_type(resource_type)
    if resource_type in ("tools", "agents"):
        raise HTTPException(400, "内置目录由代码注册，MCP 工具通过同步发现。")
    item = validate_resource(resource_type, payload)
    if resource_type == "settings":
        item["id"] = item.get("id") or ("feishu" if item["kind"] == "feishu" else uuid.uuid4().hex)
        with get_connection() as conn:
            if conn.execute("SELECT 1 FROM config_resources WHERE id=%s", (item["id"],)).fetchone():
                raise HTTPException(409, "配置已存在，请编辑现有配置。")
    saved = save_resource(resource_type, item, actor["id"])
    if resource_type == "knowledge":
        sync_bindings(resource_type, saved["id"], item)
    return {"item": saved}


@router.put("/{resource_type}/{resource_id}")
def update_resource(resource_type: str, resource_id: str, payload: dict, actor=Depends(require_admin)):
    check_type(resource_type)
    previous = get_resource(resource_type, resource_id, private=True)
    item = validate_resource(resource_type, payload, previous)
    if resource_type == "settings" and (item.get("id") not in (None, resource_id) or item["kind"] != previous["kind"]):
        raise HTTPException(400, "不能修改配置 ID 或类别。")
    saved = save_resource(resource_type, item, actor["id"], resource_id)
    if resource_type in ("knowledge", "tools", "agents"):
        sync_bindings(resource_type, resource_id, item)
    if resource_type == "settings":
        from backend.app.admin.runtime import apply_settings
        apply_settings()
    return {"item": saved}


@router.delete("/{resource_type}/{resource_id}")
def delete_resource(resource_type: str, resource_id: str, actor=Depends(require_admin)):
    check_type(resource_type)
    if resource_type not in ("knowledge", "mcp"):
        raise HTTPException(400, "该目录不支持删除。")
    before = get_resource(resource_type, resource_id)
    with get_connection() as conn:
        if resource_type == "knowledge":
            if not conn.execute("SELECT id FROM config_resources WHERE id=%s FOR UPDATE", (resource_id,)).fetchone():
                raise HTTPException(404, "知识库不存在。")
            knowledge.delete_knowledge_index(resource_id)
            conn.execute("""UPDATE config_resources SET data=jsonb_set(data,'{knowledge_base_ids}',
                COALESCE(data->'knowledge_base_ids','[]'::jsonb)-%s) WHERE resource_type='agents'""", (resource_id,))
        else:
            rows = conn.execute("SELECT id FROM config_resources WHERE resource_type='tools' AND data->>'mcp_id'=%s", (resource_id,)).fetchall()
            for row in rows:
                conn.execute("""UPDATE config_resources SET data=jsonb_set(data,'{tool_ids}',COALESCE(data->'tool_ids','[]'::jsonb)-%s)
                    WHERE resource_type='agents'""", (row[0],))
            conn.execute("DELETE FROM config_resources WHERE resource_type='tools' AND data->>'mcp_id'=%s", (resource_id,))
        conn.execute("DELETE FROM config_resources WHERE id=%s", (resource_id,))
        audit(conn, actor["id"], "delete", resource_type, resource_id, before=before)
    return {"success": True}
