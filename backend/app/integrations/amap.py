import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Iterator
from contextlib import contextmanager
from typing import TypeVar
from urllib.parse import urlencode

import httpx

from backend.app.admin.connections import mcp_rpc


MCP_URL = "https://mcp.amap.com/mcp"
WEB_URL = "https://restapi.amap.com"
ROUTE_PATHS = {
    "driving": "/v3/direction/driving",
    "walking": "/v3/direction/walking",
    "transit": "/v3/direction/transit/integrated",
    "bicycling": "/v4/direction/bicycling",
}
SDK_RESOURCES = {
    "v3/log/init": "https://restapi.amap.com/v3/log/init",
    "v3/vectormap": "https://fmap01.amap.com/v3/vectormap",
    "style2": "https://webapi.amap.com/style2",
    "v4/map/styles": "https://webapi.amap.com/v4/map/styles",
    "v4/map/styles2": "https://webapi.amap.com/v4/map/styles2",
}
SDK_HOSTS = {"mcp.amap.com", "restapi.amap.com", "webapi.amap.com", "fmap01.amap.com"}
TILE_CONTENT_TYPES = {"application/octet-stream", "application/x-protobuf", "application/protobuf"}
JSONP_CALLBACK = re.compile(r"[$A-Za-z_][$A-Za-z0-9_]*(?:\.[$A-Za-z_][$A-Za-z0-9_]*)*")
T = TypeVar("T")

KEY_ERRORS = {"10001", "10002", "10005", "10006", "10007", "10008", "10009", "10011", "10012", "10013"}
QUOTA_ERRORS = {"10003", "10004", "10010", "10014", "10015", "10019", "10020", "10021", "10022",
                "10023", "10024", "10025", "10026", "10029", "10044", "10045"}


class AmapError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def upstream_error() -> AmapError:
    return AmapError(502, "高德地图服务暂时不可用，请稍后重试。")


def configuration_error() -> AmapError:
    return AmapError(503, "高德地图服务未配置或凭据无效。")


def _quota_error() -> AmapError:
    return AmapError(503, "高德地图服务调用超限，请稍后重试。")


class _AmapUrlFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # httpx 的请求日志默认包含完整查询字符串。
        if isinstance(record.args, tuple):
            record.args = tuple(
                value.copy_with(query=None)
                if isinstance(value, httpx.URL) and value.host in SDK_HOSTS
                else value
                for value in record.args
            )
        return True


logging.getLogger("httpx").addFilter(_AmapUrlFilter())


@contextmanager
def _handle_upstream_errors() -> Iterator[None]:
    try:
        yield
    except (TimeoutError, httpx.TimeoutException):
        raise AmapError(504, "高德地图服务响应超时，请稍后重试。") from None
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status == 429:
            raise _quota_error() from None
        if status in (401, 403):
            raise configuration_error() from None
        raise upstream_error() from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise upstream_error() from None


async def with_deadline(operation: Awaitable[T], seconds: float) -> T:
    with _handle_upstream_errors():
        async with asyncio.timeout(seconds):
            return await operation


def _check_error_code(code: object) -> None:
    if str(code) in KEY_ERRORS:
        raise configuration_error()
    if str(code) in QUOTA_ERRORS:
        raise _quota_error()


def _check_result(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise upstream_error()
    _check_error_code(payload.get("infocode", payload.get("errcode")))
    if ("status" in payload and str(payload["status"]) != "1") or (
        "errcode" in payload and str(payload["errcode"]) != "0"
    ):
        raise upstream_error()
    return payload


def _sdk_content_type(body: bytes, content_type: str, callback: str, is_tile: bool) -> str:
    if is_tile and content_type in TILE_CONTENT_TYPES:
        return content_type
    text = body.decode("utf-8").strip()
    payload_text = text
    prefixes = (f"{callback}&&{callback}(", f"{callback}(") if callback else ()
    prefix = next((item for item in prefixes if text.startswith(item)), "")
    is_jsonp = bool(prefix) and text.rstrip(";").endswith(")")
    if is_jsonp:
        payload_text = text.rstrip(";")[len(prefix):-1]
    payload = _check_result(json.loads(payload_text))
    if any(name in payload for name in ("sec_code", "sec_code_debug", "jscode", "securityJsCode")):
        raise upstream_error()
    return "application/javascript" if is_jsonp else "application/json"


async def call_tool(api_key: str, name: str, arguments: dict[str, str]) -> dict:
    connection = {
        "url": f"{MCP_URL}?{urlencode({'key': api_key})}",
        "transport": "streamable_http",
        "auth_type": "none",
    }
    with _handle_upstream_errors():
        result = await mcp_rpc(connection, "tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise upstream_error()
        if isinstance(result.get("structuredContent"), dict):
            return _check_result(result["structuredContent"])
        for content in result.get("content", []):
            if isinstance(content, dict) and content.get("type") == "text":
                return _check_result(json.loads(content["text"]))
        raise upstream_error()


async def request_route(api_key: str, mode: str, params: dict[str, str]) -> dict:
    with _handle_upstream_errors():
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            response = await client.get(WEB_URL + ROUTE_PATHS[mode], params={**params, "key": api_key})
            response.raise_for_status()
            payload = _check_result(response.json())
            if mode == "bicycling":
                if str(payload.get("errcode")) != "0":
                    raise upstream_error()
                routes = payload.get("data")
            else:
                if str(payload.get("status")) != "1":
                    raise upstream_error()
                routes = payload.get("route")
                if str(payload.get("count")) == "0" and routes in (None, [], {}):
                    return {}
            if not isinstance(routes, dict):
                raise upstream_error()
            return routes


async def proxy_sdk_resource(
    path: str, query: list[tuple[str, str]], api_key: str, security_code: str,
) -> tuple[bytes, str]:
    url = SDK_RESOURCES.get(path)
    if url is None:
        raise AmapError(404, "地图资源不存在。")
    if not api_key or not security_code:
        raise configuration_error()
    params = [(key, value) for key, value in query if key.lower() not in {"key", "jscode"}]
    callbacks = [value for key, value in params if key.lower() == "callback"]
    if len(callbacks) > 1 or any(not JSONP_CALLBACK.fullmatch(value) for value in callbacks):
        raise AmapError(422, "地图资源回调无效。")
    callback = callbacks[0] if callbacks else ""
    params.extend([("key", api_key), ("jscode", security_code)])
    with _handle_upstream_errors():
        async with asyncio.timeout(10):
            async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if security_code.encode() in response.content:
                    raise upstream_error()
                return response.content, _sdk_content_type(
                    response.content, content_type, callback, path == "v3/vectormap",
                )
