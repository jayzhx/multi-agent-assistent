import json
import hashlib
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException

from backend.app.admin.storage import audit, get_resource, save_resource
from backend.app.db.database import get_connection


def auth_headers(connection):
    credential = connection.get("credential", "")
    if connection.get("auth_type") == "bearer":
        return {"Authorization": f"Bearer {credential}"}
    if connection.get("auth_type") == "header":
        return {connection["header_name"]: credential}
    return {}


def rpc_result(message):
    if message.get("error"):
        raise ValueError("MCP 服务返回协议错误，请检查服务配置。")
    if "result" not in message:
        raise ValueError("MCP 服务未返回结果。")
    if isinstance(message["result"], dict) and message["result"].get("isError"):
        raise ValueError("MCP 工具返回执行错误，请检查服务日志。")
    return message["result"]


async def mcp_rpc(connection, method, params=None):
    headers = {**auth_headers(connection), "Accept": "application/json, text/event-stream"}
    initialize = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": "initialize", "params": {
        "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "travel-admin", "version": "1.0"}}}
    initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    request = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method, "params": params or {}}

    async def invoke(exchange):
        if method != "tools/list":
            return await exchange(request)
        tools = []
        for _ in range(20):
            result = await exchange(request)
            tools.extend(result.get("tools", []))
            if not result.get("nextCursor"):
                return {"tools": tools}
            request["id"] = uuid.uuid4().hex
            request["params"] = {"cursor": result["nextCursor"]}
        raise ValueError("MCP 工具分页过多。")
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        if connection["transport"] == "sse":
            async with client.stream("GET", connection["url"], headers=headers) as stream:
                stream.raise_for_status()
                lines = stream.aiter_lines()
                endpoint = None
                event = ""
                async for line in lines:
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:") and event == "endpoint":
                        endpoint = urljoin(connection["url"], line[5:].strip())
                        break
                if not endpoint or urlparse(endpoint).netloc != urlparse(connection["url"]).netloc:
                    raise ValueError("MCP SSE 消息地址无效。")

                async def exchange(payload):
                    response = await client.post(endpoint, json=payload, headers=auth_headers(connection))
                    response.raise_for_status()
                    if "id" not in payload:
                        return {}
                    async for line in lines:
                        if line.startswith("data:"):
                            message = json.loads(line[5:].strip())
                            if message.get("id") == payload["id"]:
                                return rpc_result(message)
                    raise ValueError("MCP SSE 连接提前关闭。")

                await exchange(initialize)
                await exchange(initialized)
                return await invoke(exchange)

        session_headers = dict(headers)

        async def exchange(payload):
            async with client.stream("POST", connection["url"], json=payload, headers=session_headers) as response:
                response.raise_for_status()
                if response.headers.get("mcp-session-id"):
                    session_headers["Mcp-Session-Id"] = response.headers["mcp-session-id"]
                if "id" not in payload:
                    return {}
                if "text/event-stream" in response.headers.get("content-type", ""):
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            message = json.loads(line[5:].strip())
                            if message.get("id") == payload["id"]:
                                return rpc_result(message)
                    raise ValueError("MCP 未返回对应的事件结果。")
                message = json.loads(await response.aread())
                return rpc_result(message)

        initialization = await exchange(initialize)
        session_headers["MCP-Protocol-Version"] = initialization.get("protocolVersion", "2024-11-05")
        await exchange(initialized)
        try:
            return await invoke(exchange)
        finally:
            if session_headers.get("Mcp-Session-Id"):
                try:
                    await client.delete(connection["url"], headers=session_headers)
                except httpx.HTTPError:
                    pass


async def check_mcp(connection_id, actor_id, *, sync=False):
    connection = get_resource("mcp", connection_id, private=True)
    start = time.monotonic()
    try:
        result = await mcp_rpc(connection, "tools/list")
        discovered = result.get("tools", [])
        if sync:
            ids = []
            for tool in discovered:
                tool_id = "mcp-" + hashlib.sha256(f"{connection_id}:{tool['name']}".encode()).hexdigest()[:32]
                ids.append(tool_id)
                try:
                    previous = get_resource("tools", tool_id, private=True)
                except HTTPException:
                    previous = {}
                save_resource("tools", {"name": tool["name"], "source": "mcp", "mcp_id": connection_id,
                              "description": tool.get("description", ""), "input_schema": tool.get("inputSchema", {"type": "object"}),
                              "agent_ids": previous.get("agent_ids", []), "enabled": previous.get("enabled", True),
                              "approval_policy": previous.get("approval_policy", "always")}, actor_id, tool_id)
            with get_connection() as conn:
                conn.execute("""UPDATE config_resources SET data=jsonb_set(data,'{enabled}','false')
                    WHERE resource_type='tools' AND data->>'mcp_id'=%s AND NOT(id=ANY(%s))""", (connection_id, ids))
        status = {"runtime_status": "connected", "last_checked": datetime.now(timezone.utc).isoformat(),
                  "last_error": "", "tool_count": len(discovered)}
        save_resource("mcp", status, actor_id, connection_id, audit_action="sync_tools" if sync else "test_connection")
        return {"success": True, "tools": discovered, "duration_ms": round((time.monotonic() - start) * 1000)}
    except (httpx.HTTPError, ValueError, KeyError) as error:
        message = str(error) if isinstance(error, ValueError) else f"MCP 连接失败（{type(error).__name__}），请检查地址、协议和凭据。"
        save_resource("mcp", {"runtime_status": "failed", "last_error": message,
                      "last_checked": datetime.now(timezone.utc).isoformat()}, actor_id, connection_id,
                      audit_action="sync_tools" if sync else "test_connection", audit_result="failed")
        return {"success": False, "error_message": message}


async def check_setting(setting_id, actor_id):
    setting = get_resource("settings", setting_id, private=True)
    start = time.monotonic()
    try:
        if setting["kind"] == "model":
            if not setting.get("base_url") or not setting.get("model"):
                raise ValueError("请先配置模型地址和名称。")
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(setting["base_url"].rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {setting.get('api_key', '')}"},
                    json={"model": setting["model"], "messages": [{"role": "user", "content": "Reply OK"}], "max_tokens": 8})
                response.raise_for_status()
                data = response.json()
                success = bool(data.get("choices"))
        elif setting["kind"] == "feishu":
            from backend.app.integrations.feishu.approval_service import check_feishu_readiness
            data = await check_feishu_readiness()
            success = bool(data["token_valid"] and data.get("approval_definition_access"))
        else:
            raise ValueError("集成配置暂不提供统一的连接测试。")
        result = {"success": success, "duration_ms": round((time.monotonic() - start) * 1000)}
        if not success:
            result["error_message"] = "连接未通过，请检查模型权限或飞书审批权限与必填配置。"
    except (httpx.HTTPError, ValueError):
        result = {"success": False, "error_message": "连接测试失败，请检查地址、模型名称、凭据与服务权限。"}
    with get_connection() as conn:
        audit(conn, actor_id, "test_connection", "settings", setting_id, result="success" if result["success"] else "failed", details=result)
    return result
