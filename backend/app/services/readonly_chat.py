"""在业务图暂停期间运行独立的主助手只读查询。"""

import asyncio
import uuid

from langchain_core.messages import AIMessage, HumanMessage

from backend.app.admin.runtime import assistant_runnable, tool_node
from backend.app.agents import graph as agent_graph
from backend.app.agents.assistants.primary_assistant import primary_assistant_runnable
from backend.app.core.agent_policy import PRIMARY_READ_TOOLS
from backend.app.core.operation_audit import audit_assistant
from backend.app.db.database import get_connection
from backend.app.db.user_data_manager import session_belongs_to_user


async def process_readonly_query(session_data, user_message, emit=None):
    session_id = session_data["session_id"]
    request = {**session_data.get("config", {}), "thread_id": session_id}
    user_id = request.get("user_id")
    if not user_id or not await asyncio.to_thread(session_belongs_to_user, session_id, user_id):
        raise ValueError("会话不存在或不属于当前用户。")
    config = {"configurable": request}

    def read_history():
        with get_connection(rows_as_dict=True) as conn:
            return conn.execute("""SELECT h.user_message,h.ai_response FROM chat_history h
                JOIN user_sessions s ON s.session_id=h.session_id
                WHERE s.session_id=%s AND s.user_id=%s ORDER BY h.created_time DESC,h.id DESC LIMIT 10""",
                (session_id, user_id)).fetchall()

    messages = []
    for row in reversed(await asyncio.to_thread(read_history)):
        messages.extend([HumanMessage(content=row["user_message"]), AIMessage(content=row["ai_response"])])
    messages.append(HumanMessage(content=user_message))
    state = {"messages": messages, "user_info": "", "knowledge_search_count": 0}
    checked = await asyncio.to_thread(agent_graph.guardrail_check, state, config)
    step_id = "readonly-" + uuid.uuid4().hex

    async def finish(answer):
        if emit is not None:
            await emit({"type": "delta", "content": answer})
            await emit({"type": "step", "id": step_id, "title": "主助手只读查询", "status": "completed"})
        return answer

    if emit is not None:
        await emit({"type": "step", "id": step_id, "title": "主助手只读查询", "status": "running"})
    if checked.get("guardrail_blocked"):
        return await finish("\n".join(str(message.content) for message in checked.get("messages", [])))

    runnable = assistant_runnable("primary_assistant", primary_assistant_runnable, state, read_only=True)
    executor = tool_node([], read_only=True)
    tool_count = 0
    # 本轮消息与工具结果仅保存在局部上下文，绝不写入或恢复原业务图的检查点。
    for _ in range(4):
        with audit_assistant("primary_assistant", config):
            result = await runnable.ainvoke(state, config)
        calls = getattr(result, "tool_calls", [])
        if not calls:
            content = result.content
            answer = "".join(block.get("text", "") for block in content if isinstance(block, dict)) if isinstance(content, list) else content
            return await finish(answer or "暂未获得明确查询结果，请在我的订单或审批操作页面核对。")
        if any(call["name"] not in PRIMARY_READ_TOOLS for call in calls):
            return await finish("当前会话存在待审批操作，本轮仅支持 FAQ、订单和待审批只读查询。请通过审批操作处理现有事项，再发起新的业务。")
        tool_count += len(calls)
        if tool_count > 8:
            break
        state["messages"].append(result)
        results = await asyncio.to_thread(executor.invoke, state, config)
        state["messages"].extend(results["messages"])
    return await finish("本轮只读查询已达到次数上限，请在我的订单或审批操作页面核对。原待审批业务未执行。")
