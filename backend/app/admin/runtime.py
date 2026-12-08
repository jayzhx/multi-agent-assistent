import asyncio
import time
from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException

from backend.app.admin.storage import audit, get_resource, resource_list
from backend.app.db.database import get_connection
from backend.app.core.settings import get_settings
from backend.app.core.agent_policy import PRIMARY_READ_TOOLS, agent_tool_allowed
from backend.app.core.operation_audit import audit_context


def schema_model(schema, name="McpArguments"):
    from pydantic.v1 import Field, create_model

    def field_type(field):
        if field.get("enum"):
            return Literal[tuple(field["enum"])]
        kind = field.get("type")
        if kind == "object":
            return schema_model(field, name + "Nested") if field.get("properties") else dict
        if kind == "array":
            return list[field_type(field.get("items", {}))]
        return {"string": str, "integer": int, "number": float, "boolean": bool}.get(kind, Any) if isinstance(kind, str) else Any

    return create_model(name, **{key: (field_type(field), Field(... if key in schema.get("required", []) else field.get("default"),
                                description=field.get("description", ""))) for key, field in schema.get("properties", {}).items()})


def apply_settings():
    from backend.app.core.settings import Config
    try:
        item = get_resource("settings", "feishu", private=True)
    except HTTPException:
        return
    mapping = {"app_id": "FEISHU_APP_ID", "app_secret": "FEISHU_APP_SECRET", "approval_code": "FEISHU_APPROVAL_CODE",
               "applicant_user_id": "FEISHU_APPLICANT_USER_ID", "form_field_id": "FEISHU_FORM_FIELD_ID", "enabled": "FEISHU_ENABLED"}
    for key, setting in mapping.items():
        if key in item:
            setattr(Config, setting, item[key])


def requires_approval(tool_name):
    from backend.app.admin.catalog import WRITE_TOOLS
    if tool_name in PRIMARY_READ_TOOLS:
        return False
    if tool_name in WRITE_TOOLS:
        return True
    try:
        item = get_resource("tools", tool_name)
    except HTTPException:
        return False
    return item.get("approval_policy", "always") != "never"


def check_tool_enabled(tool_name, agent_id=None):
    if agent_id:
        if not agent_tool_allowed(agent_id, tool_name):
            raise ValueError("该工具超出当前助手职责范围，请交由对应业务助手处理。")
        agent = get_resource("agents", agent_id)
        if not agent.get("enabled") or tool_name not in agent.get("tool_ids", []):
            raise ValueError("智能体已停用或工具绑定已变更，原审批操作不能执行。")
    try:
        item = get_resource("tools", tool_name)
    except HTTPException:
        return
    if not item.get("enabled", True):
        raise ValueError(f"工具 {tool_name} 已被管理员停用。")
    if item.get("source") == "mcp" and not get_resource("mcp", item["mcp_id"]).get("enabled"):
        raise ValueError("MCP 服务已停用。")


def mcp_tools():
    from langchain_core.tools import StructuredTool
    from backend.app.admin.connections import mcp_rpc
    results = []
    for item in resource_list("tools"):
        if item.get("source") != "mcp" or not item.get("enabled"):
            continue
        connection = get_resource("mcp", item["mcp_id"], private=True)
        if not connection.get("enabled"):
            continue

        def build_call(tool, connection):
            async def call(**arguments):
                check_tool_enabled(tool["id"])
                return await mcp_rpc(connection, "tools/call", {"name": tool["name"], "arguments": arguments})
            return call

        call = build_call(item, connection)

        def build_sync(async_call):
            def sync_call(**arguments):
                return asyncio.run(async_call(**arguments))
            return sync_call

        results.append(StructuredTool(name=item["id"], description=item["description"] or item["name"],
                                     args_schema=schema_model(item["input_schema"]), func=build_sync(call), coroutine=call))
    return results


def assistant_runnable(agent_id, original, state, *, read_only=False):
    from langchain_core.messages import AIMessage
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda
    from langchain_openai import ChatOpenAI
    from backend.app.admin.catalog import agent_components, builtin_tools
    from backend.app.agents.assistants.primary_assistant import (
        PRIMARY_INSTRUCTIONS, READ_ONLY_INSTRUCTIONS, is_tourism_city_scope_query,
        normalize_primary_prompt, tourism_city_scope,
    )
    city_scope_query = agent_id == "primary_assistant" and is_tourism_city_scope_query(state.get("messages", []))
    try:
        agent = get_resource("agents", "agent-" + agent_id)
    except HTTPException:
        if city_scope_query:
            return RunnableLambda(lambda _: AIMessage(content=tourism_city_scope()))
        if read_only:
            from backend.app.agents.assistants.assistant_base import llm
            from backend.app.agents.assistants.primary_assistant import primary_assistant_tools
            prompt = ChatPromptTemplate.from_messages([
                ("system", PRIMARY_INSTRUCTIONS + READ_ONLY_INSTRUCTIONS +
                 "\n旅游攻略城市范围说明：{tourism_city_scope}\n当前时间：{time}。"),
                ("placeholder", "{messages}"),
            ]).partial(time=datetime.now, tourism_city_scope=tourism_city_scope)
            return prompt | llm.bind_tools([item for item in primary_assistant_tools
                                           if getattr(item, "name", "") in PRIMARY_READ_TOOLS])
        return original
    if not agent["enabled"]:
        return RunnableLambda(lambda _: AIMessage(content="该智能体已停用，请联系管理员。"))
    setting = get_resource("settings", agent["model_id"], private=True)
    if not setting["enabled"]:
        return RunnableLambda(lambda _: AIMessage(content="模型服务已停用，请联系管理员。"))
    # 城市范围直接读取现行元数据，普通聊天与待审批只读查询共用，避免模型复述旧名单。
    if city_scope_query:
        return RunnableLambda(lambda _: AIMessage(content=tourism_city_scope()))
    _, original_tools = agent_components(agent_id)
    builtin = builtin_tools()
    configs = {item["id"]: item for item in resource_list("tools")}
    def allowed(tool_name):
        return agent_tool_allowed(agent_id, tool_name) and (not read_only or tool_name in PRIMARY_READ_TOOLS)
    tools = [builtin[tool_id].copy(update={"description": configs[tool_id]["description"]})
             for tool_id in agent["tool_ids"] if tool_id in builtin and configs[tool_id]["enabled"] and allowed(tool_id)]
    # 保留委派与返回控制工具，业务工具按管理员绑定装配。
    tools.extend(item for item in original_tools
                 if getattr(item, "name", getattr(item, "__name__", "")) not in builtin
                 and allowed(getattr(item, "name", getattr(item, "__name__", ""))))
    tools.extend({"type": "function", "function": {"name": item["id"], "description": item["description"] or item["name"],
                   "parameters": item["input_schema"]}} for item in configs.values()
                 if item.get("source") == "mcp" and item["id"] in agent["tool_ids"] and item.get("enabled")
                  and allowed(item["id"])
                 and get_resource("mcp", item["mcp_id"]).get("enabled"))
    from backend.app.agents.tools.lookup import RETRIEVAL_INSTRUCTIONS
    prompt_text = agent["prompt"]
    if agent_id == "primary_assistant":
        prompt_text = normalize_primary_prompt(prompt_text)
        instructions = "" if PRIMARY_INSTRUCTIONS in prompt_text else "\n平台职责规则（优先于旧版职责说明）：" + PRIMARY_INSTRUCTIONS
        if "{tourism_city_scope}" not in prompt_text:
            instructions += "\n旅游攻略城市范围说明：{tourism_city_scope}"
    else:
        instructions = "" if RETRIEVAL_INSTRUCTIONS in prompt_text else RETRIEVAL_INSTRUCTIONS
    if agent_id in {"update_flight", "book_hotel"}:
        from backend.app.agents.tools.travel import TRAVEL_INSTRUCTIONS
        if TRAVEL_INSTRUCTIONS not in prompt_text:
            instructions += TRAVEL_INSTRUCTIONS
    if agent_id == "book_hotel":
        from backend.app.agents.tools.travel import LOCAL_HOTEL_INSTRUCTIONS
        if LOCAL_HOTEL_INSTRUCTIONS not in prompt_text:
            instructions += LOCAL_HOTEL_INSTRUCTIONS
    if read_only:
        instructions += READ_ONLY_INSTRUCTIONS
    if agent_id != "primary_assistant" and state.get("knowledge_search_count", 0) >= 4:
        tools = [item for item in tools if getattr(item, "name", "") != "search_knowledge"]
        instructions += "\n本次请求已达到知识库检索上限，请直接综合已有资料回答并说明信息不足之处。"
    prompt = ChatPromptTemplate.from_messages([("system", prompt_text + instructions),
                                             ("placeholder", "{messages}")]).partial(time=datetime.now)
    if agent_id == "primary_assistant":
        prompt = prompt.partial(tourism_city_scope=tourism_city_scope)
    model = ChatOpenAI(model=setting["model"], api_key=setting.get("api_key") or "unused",
                       base_url=setting["base_url"], extra_body={"enable_thinking": False}, temperature=1,
                       max_tokens=get_settings().MAX_TOKENS)
    return prompt | (model.bind_tools(tools) if tools else model)


def tool_node(original_tools, *, read_only=False):
    from hashlib import sha256
    from langchain_core.messages import AIMessage, ToolMessage
    from langchain_core.runnables import RunnableLambda
    from langgraph.prebuilt import ToolNode
    from backend.app.admin.catalog import builtin_tools
    from backend.app.core.logger import logger

    def execute(state, config):
        calls = state["messages"][-1].tool_calls
        node = config.get("metadata", {}).get("langgraph_node", "")
        agent_id = node.removesuffix("_safe_tools").removesuffix("_sensitive_tools")
        if read_only or node in {"primary_assistant_tools", "primary_assistant_sensitive_tools"}:
            agent_id = "primary_assistant"
        registry = {item.name: item for item in original_tools if hasattr(item, "name")}
        registry.update(builtin_tools())
        if agent_id != "primary_assistant":
            registry.update({item.name: item for item in mcp_tools()})
        results = []
        travel_searches = dict(state.get("travel_searches", {}))
        booking_drafts = dict(state.get("booking_drafts", {}))
        search_count = state.get("knowledge_search_count", 0)
        for call in calls:
            started = time.monotonic()
            try:
                if read_only and call["name"] not in PRIMARY_READ_TOOLS:
                    raise ValueError("待审批期间仅支持 FAQ、订单和待审批只读查询。")
                check_tool_enabled(call["name"], "agent-" + agent_id if call["name"] != "CompleteOrEscalate" else None)
                if call["name"] == "search_knowledge":
                    if search_count >= 4:
                        results.append(ToolMessage(content="已达到本次请求的检索次数上限，请基于已有资料回答并说明缺失信息。",
                                                   name=call["name"], tool_call_id=call["id"]))
                        continue
                    search_count += 1
                request = config.get("configurable", {})
                key = f"{request.get('thread_id', '')}:{request.get('approval_request_id', '')}:{call['id']}"
                child_config = {**config, "configurable": {**request,
                    "order_request_id": sha256(key.encode()).hexdigest(),
                    "order_tool_call_id": call["id"],
                    "travel_searches": travel_searches, "booking_drafts": booking_drafts,
                    "retrieval_messages": state.get("messages", [])}}
                # 统一走 ToolNode 的异步接口，兼容仅实现 coroutine 的业务工具。
                result = asyncio.run(ToolNode(list(registry.values())).ainvoke(
                    {"messages": [AIMessage(content="", tool_calls=[call])]}, child_config))
                message = result["messages"][0]
                artifact = getattr(message, "artifact", None) or {}
                travel_searches.update(artifact.get("travel_searches", {}))
                booking_drafts.update(artifact.get("booking_drafts", {}))
            except Exception as error:
                message = ToolMessage(content=f"工具执行失败：{error}", name=call["name"],
                                      tool_call_id=call["id"], status="error")
            failed = getattr(message, "status", "success") == "error"
            if failed and call["name"].startswith("search_"):
                message = message.copy(update={"content": str(message.content) +
                    "\n查询未完成，请如实说明查询失败；只有查询成功返回空结果时才能说明没有可用产品或资料。"})
            results.append(message)
            try:
                from backend.app.admin.catalog import WRITE_TOOLS
                context = audit_context.get()
                if context is not None:
                    context.setdefault("tool_calls", []).append({"name": call["name"], "agent_id": agent_id,
                                                                "parameter_fields": sorted(call.get("args", {})),
                                                                "result": "failed" if failed else "success"})
                details = {"agent_id": agent_id, "session_id": config.get("configurable", {}).get("thread_id"),
                           "parameter_fields": sorted(call.get("args", {})), "tool_call_id": call["id"],
                           "duration_ms": round((time.monotonic() - started) * 1000)}
                if failed:
                    details["error"] = str(message.content)[:2000]
                with get_connection() as conn:
                    audit(conn, config.get("configurable", {}).get("user_id"), "invoke_tool", "tools", call["name"],
                          result="failed" if failed else "success", category="tool_error" if failed else "order" if call["name"] in WRITE_TOOLS else "chat",
                          details=details)
            except Exception:
                # 审计失败不能覆盖已经执行的工具结果，否则重试可能重复操作。
                logger.exception("保存工具审计失败")
        return {"messages": results, "knowledge_search_count": search_count,
                "travel_searches": travel_searches, "booking_drafts": booking_drafts}

    return RunnableLambda(execute)


async def execute_mcp_approved(tool_name, arguments):
    from backend.app.admin.connections import mcp_rpc
    check_tool_enabled(tool_name)
    item = get_resource("tools", tool_name)
    connection = get_resource("mcp", item["mcp_id"], private=True)
    return await mcp_rpc(connection, "tools/call", {"name": item["name"], "arguments": arguments})
