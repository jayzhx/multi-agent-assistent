from backend.app.db.database import get_connection
from backend.app.core.logger import logger
from qdrant_client import QdrantClient
from backend.app.core.settings import get_settings
from typing import List, Dict, Callable

from langchain_core.messages import ToolMessage
from backend.app.core.state import State

settings = get_settings()


def normalize_location_keyword(value: str) -> str:
    """提取城市或行政区核心名称，用于数据库模糊匹配。"""
    normalized = value.strip()
    original = normalized
    for prefix in ("深圳市", "深圳"):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
            break
    for suffix in ("国际机场", "机场", "市", "区", "县"):
        if normalized.endswith(suffix):
            normalized = normalized[:-len(suffix)]
            break
    return normalized or original


def create_entry_node(assistant_name: str, new_dialog_state: str) -> Callable:
    def entry_node(state: State) -> dict:
        # 处理消息中的全部工具调用，而不只是第一个
        last_message = state["messages"][-1]
        tool_messages = []
        
        if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
            for tool_call in last_message.tool_calls:
                recovery_instructions = ""
                if tool_call["name"] in {"search_car_rentals", "book_flight"}:
                    recovery_instructions = (
                        "上方业务工具调用尚未执行，本条消息仅表示任务转交。请结合原调用参数和用户需求重新处理。"
                        "查询成功返回空结果后才能说明没有可用产品；查询失败时应明确说明查询未完成。"
                        "预订前必须核对报价和用户确认，并通过已有审批流程提交。"
                    )
                tool_messages.append(
                    ToolMessage(
                        content=(
                            f"当前由 {assistant_name} 接手处理。请结合上方主助手与用户之间的对话继续完成任务。"
                            f"用户的诉求尚未满足，请使用提供的工具继续协助用户。请记住，你当前扮演的是 {assistant_name}，"
                            "预订、修改或其他操作只有在成功调用对应工具后才算真正完成。"
                            "如果用户改变主意，或需要处理其他类型的任务，请调用 CompleteOrEscalate，将控制权交还给主助手。"
                            "不要特别说明你的身份，只需继续以该助手的身份代理处理即可。" + recovery_instructions
                        ),
                        tool_call_id=tool_call["id"],
                    )
                )
        else:
            # 未发现工具调用时的兜底处理（正常委派流程中一般不会发生）
            tool_messages.append(
                ToolMessage(
                    content=(
                        f"当前由 {assistant_name} 接手处理。请结合上方主助手与用户之间的对话继续完成任务。"
                        f"用户的诉求尚未满足，请使用提供的工具继续协助用户。请记住，你当前扮演的是 {assistant_name}，"
                        "预订、修改或其他操作只有在成功调用对应工具后才算真正完成。"
                        "如果用户改变主意，或需要处理其他类型的任务，请调用 CompleteOrEscalate，将控制权交还给主助手。"
                        "不要特别说明你的身份，只需继续以该助手的身份代理处理即可。"
                    ),
                    tool_call_id="fallback_tool_call_id",
                )
            )
        
        return {
            "messages": tool_messages,
            "dialog_state": new_dialog_state,
        }
    return entry_node


def download_and_prepare_db():
    """验证 PostgreSQL 数据库连接可用。"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")

def handle_tool_error(state) -> dict:
    error = state.get("error")
    tool_calls = state["messages"][-1].tool_calls
    return {
        "messages": [
            {
                "type": "tool",
                "content": f"错误信息：{repr(error)}\n请修正后重新尝试。",
                "tool_call_id": tc["id"],
            }
            for tc in tool_calls
        ]
    }

def create_tool_node_with_fallback(tools: list):
    from backend.app.admin.runtime import tool_node
    return tool_node(tools)

def get_qdrant_client():
    settings = get_settings()
    try:
        # 如果提供了 API Key（云端 Qdrant），则使用认证；否则按本地方式直接连接
        if settings.QDRANT_KEY:
            client = QdrantClient(
                url=settings.QDRANT_URL, 
                api_key=settings.QDRANT_KEY,
                timeout=60  # 将超时时间提高到 60 秒
            )
        else:
            client = QdrantClient(url=settings.QDRANT_URL, timeout=60)
        # 测试连接
        collections = client.get_collections()
        logger.info(f"Qdrant 连接成功，当前发现 {len(collections.collections)} 个已存在集合。")
        return client
    except Exception as e:
        logger.error(f"连接 Qdrant 服务器失败，地址：{settings.QDRANT_URL}。错误信息：{str(e)}")
        raise

def flight_info_to_string(flight_info: List[Dict]) -> str:
    info_lines = [] 
    i = 0
    for flight in flight_info:
        i += 1
        line = (
            f"机票 [{i}]：\n"
            f"票号：{flight['ticket_no']}\n"
            f"预订编号：{flight['book_ref']}\n"
            f"航班 ID：{flight['flight_id']}\n"
            f"航班号：{flight['flight_no']}\n"
            f"出发：{flight['departure_airport']}，时间：{flight['scheduled_departure']}\n"
            f"到达：{flight['arrival_airport']}，时间：{flight['scheduled_arrival']}\n"
            f"座位号：{flight['seat_no']}\n"
            f"舱位等级：{flight['fare_conditions']}\n"
            f"\n\n"
        )
        info_lines.append(line)

    info_lines = f"用户当前已预订的航班信息如下：\n" + "\n".join(info_lines)

    return "\n".join(info_lines)
