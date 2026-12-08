# backend/app/services/chat_service.py
"""
该模块提供一个基于 LangGraph 多智能体系统处理用户消息的服务。
它封装了 main.py 中的核心对话逻辑，使其能够在 Web 应用场景下复用。
"""

import asyncio
import hashlib
import json
from typing import Dict, Any, Callable, Awaitable
from langchain_core.messages import ToolMessage, AIMessage
from backend.app.agents.graph import multi_agentic_graph
from backend.app.core.logger import logger
from backend.app.db.session_lock import SessionBusyError, session_lock
from backend.app.core.humanloop_manager import APPROVAL_DISABLED_MESSAGE, approvals_enabled
from backend.app.core.operation_audit import audit_error

# 尝试加载会话与审批持久化能力
try:
    from backend.app.db.user_data_manager import (
        add_operation_log,
        claim_pending_action,
        resolve_pending_action,
        get_pending_action,
        get_processing_action,
        record_action_decision,
        set_pending_action,
    )
    WEB_APP_AVAILABLE = True
except ImportError as e:
    logger.warning(f"Web 应用模块不可用，HITL 功能将受到限制。错误信息：{e}")
    WEB_APP_AVAILABLE = False


FLOW_NODES = {
    "fetch_user_info": "读取会话上下文",
    "guardrail_check": "检查出行需求",
    "primary_assistant": "旅程助手分析需求",
    "update_flight": "交通助手处理",
    "book_hotel": "酒店助手处理",
    "book_car_rental": "租车助手处理",
    "book_excursion": "行程助手处理",
    "enter_update_flight": "转交交通助手",
    "enter_book_hotel": "转交酒店助手",
    "enter_book_car_rental": "转交租车助手",
    "enter_book_excursion": "转交行程助手",
    "leave_skill": "返回旅程助手",
}
ANSWER_NODES = {"primary_assistant", "update_flight", "book_hotel", "book_car_rental", "book_excursion"}
FLOW_TOOLS = {
    "search_trains": "查询火车高铁", "book_train": "预订火车模拟订单", "update_train": "修改火车订单", "cancel_train": "取消火车订单",
    "search_hotel_rooms": "查询酒店房型", "prepare_travel_booking": "准备预订信息",
    "search_faq": "查询相关材料", "fetch_pending_action": "查询待审批内容",
    "search_knowledge": "检索知识库",
    "fetch_user_flight_information": "读取已有航班信息", "search_flights": "查询航班",
    "lookup_policy": "检索出行政策", "fetch_user_orders": "查询我的订单", "fetch_order_detail": "读取订单详情",
    "search_hotels": "查询酒店", "book_hotel": "预订酒店", "update_hotel": "修改酒店订单", "cancel_hotel": "取消酒店订单",
    "search_car_rentals": "查询租车", "book_car_rental": "预订租车", "update_car_rental": "修改租车订单", "cancel_car_rental": "取消租车订单",
    "search_trip_recommendations": "查询行程推荐", "book_excursion": "预订行程", "update_excursion": "修改行程", "cancel_excursion": "取消行程",
    "book_flight": "预订航班", "update_ticket_to_new_flight": "办理航班改签", "cancel_ticket": "取消机票", "retry_order_booking": "重试订单预订",
    "ToFlightBookingAssistant": "转交交通助手", "ToHotelBookingAssistant": "转交酒店助手",
    "ToBookCarRental": "转交租车助手", "ToBookExcursion": "转交行程助手", "CompleteOrEscalate": "返回旅程助手",
}
StreamEmitter = Callable[[Dict[str, Any]], Awaitable[None]]


async def message_events(user_message, langgraph_config, emit):
    """保留原有状态处理，只向页面转发正文和可核对的流程摘要。"""
    inputs = {"messages": [("user", user_message)], "knowledge_search_count": 0}
    if emit is None:
        yield await asyncio.to_thread(multi_agentic_graph.invoke, inputs, langgraph_config)
        return

    async for event in multi_agentic_graph.astream_events(
        inputs, langgraph_config, version="v2", stream_mode="values"
    ):
        kind = event["event"]
        name = event.get("name", "")
        node = event.get("metadata", {}).get("langgraph_node")
        data = event.get("data", {})
        if kind == "on_chat_model_stream" and node in ANSWER_NODES:
            content = getattr(data.get("chunk"), "content", "")
            # 不转发模型附加字段中的内部推理或工具参数。
            if isinstance(content, list):
                content = "".join(block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") == "text")
            if content:
                await emit({"type": "delta", "content": content, "message_id": str(event.get("run_id", ""))})
        elif kind in {"on_chain_start", "on_chain_end"} and name == node and node in FLOW_NODES:
            await emit({"type": "step", "id": str(event["run_id"]), "title": FLOW_NODES[node],
                        "status": "running" if kind == "on_chain_start" else "completed"})
        elif kind in {"on_tool_start", "on_tool_end"}:
            await emit({"type": "step", "id": str(event["run_id"]), "title": FLOW_TOOLS.get(name, f"调用服务 · {name}"),
                        "status": "running" if kind == "on_tool_start" else "completed"})
            if kind == "on_tool_end":
                output = data.get("output")
                artifact = getattr(output, "artifact", None) or {}
                for result_set in artifact.get("result_sets", []):
                    await emit({"type": "travel_results", "result_set": result_set})
                for draft in artifact.get("drafts", []):
                    await emit({"type": "booking_draft", "draft": draft})
        elif kind == "on_chain_stream" and event.get("parent_ids") == []:
            state = data.get("chunk", {})
            if isinstance(state, dict) and "messages" in state:
                yield state


WAITING_MESSAGE = "敏感操作需要用户审批，请先批准或拒绝该操作。"
UNCERTAIN_MESSAGE = "上次操作尚未完成结果核对，暂不重复执行。请核对订单或联系管理员处理。"


def graph_config(session_data):
    config = dict(session_data.get("config", {}))
    if not config.get("thread_id") and session_data.get("session_id"):
        config["thread_id"] = session_data["session_id"]
    return {"configurable": config, "recursion_limit": 50}


def sensitive_node(snapshot):
    return next((node for node in getattr(snapshot, "next", ()) if node.endswith("_sensitive_tools")), None)


def message_text(message):
    content = getattr(message, "content", "")
    if isinstance(content, list):
        return "".join(block.get("text", "") for block in content if isinstance(block, dict))
    return content or ""


async def save_graph_approval(session_data, snapshot, emit=None):
    node = sensitive_node(snapshot)
    messages = snapshot.values.get("messages", [])
    calls = getattr(messages[-1], "tool_calls", []) if messages else []
    if not node or not calls:
        raise ValueError("敏感中断缺少工具调用，无法创建审批。")
    if not WEB_APP_AVAILABLE:
        return WAITING_MESSAGE
    checkpoint = getattr(snapshot, "config", {}) or {}
    action = {"tool_calls": calls, "agent_id": "agent-" + node.removesuffix("_sensitive_tools"),
              "graph_node": node, "checkpoint_id": checkpoint.get("configurable", {}).get("checkpoint_id"),
              "request_id": hashlib.sha256(json.dumps((session_data["session_id"],
                  checkpoint.get("configurable", {}).get("checkpoint_id"), node, calls), sort_keys=True).encode()).hexdigest()}
    from backend.app.services.travel_actions import collect_booking_snapshots
    try:
        action["booking_snapshots"] = collect_booking_snapshots(calls, snapshot.values, graph_config(session_data))
    except ValueError as error:
        # 错误参数不能让图永远停在没有审批记录的敏感节点。
        messages = [ToolMessage(tool_call_id=call['id'], name=call['name'], status='error',
                                content='未创建审批，工具未执行：' + str(error)) for call in calls]
        await asyncio.to_thread(multi_agentic_graph.update_state, graph_config(session_data), {'messages': messages}, as_node=node)
        return '预订信息尚不能提交审批：' + str(error)
    previous = get_pending_action(session_data["session_id"])
    if previous and previous.get("graph_node") == node and previous.get("tool_calls") == calls and previous.get("checkpoint_id") == action["checkpoint_id"]:
        return WAITING_MESSAGE
    from backend.app.services.travel_actions import assert_unused_booking_drafts
    try:
        assert_unused_booking_drafts(action.get('booking_snapshots'), session_data['session_id'])
    except ValueError as error:
        messages = [ToolMessage(tool_call_id=call['id'], name=call['name'], status='error', content=str(error)) for call in calls]
        await asyncio.to_thread(multi_agentic_graph.update_state, graph_config(session_data), {'messages': messages}, as_node=node)
        return str(error)
    action_id = set_pending_action(session_data["session_id"], action)
    if emit is not None:
        from backend.app.services.travel_selection import public_draft
        for quote in action.get('booking_snapshots', {}).values():
            draft = snapshot.values.get('booking_drafts', {}).get(quote.get('draft_id'))
            if draft:
                await emit({'type': 'booking_draft', 'draft': {**public_draft(draft), 'submitted': True}})
        await emit({"type": "step", "id": f"approval-{action_id}", "title": "等待你确认敏感操作", "status": "waiting"})
    try:
        from backend.app.integrations.feishu.approval_service import create_approval_instance
        await create_approval_instance(action_id, action)
    except Exception as error:
        add_operation_log(session_data["session_id"], {"type": "error", "title": "飞书审批创建失败", "content": str(error)})
    return WAITING_MESSAGE


def processing_results(snapshot, action):
    """只接受本审批调用的完整真实结果，不能据聊天文本猜测执行状态。"""
    calls = action.get("tool_calls", [])
    messages = snapshot.values.get("messages", [])
    call_message_index = next((index for index in range(len(messages) - 1, -1, -1)
        if isinstance(messages[index], AIMessage) and messages[index].tool_calls == calls), None)
    if call_message_index is None:
        return []
    results = {message.tool_call_id: message for message in messages[call_message_index + 1:]
               if isinstance(message, ToolMessage)}
    if not calls or not all(call["id"] in results for call in calls):
        return []
    return [results[call["id"]] for call in calls]


def recover_processing_action(session_id, snapshot):
    processing = get_processing_action(session_id)
    if not processing:
        return None
    action = processing["action"]
    results = processing_results(snapshot, action) if action.get("graph_node") else []
    if not results:
        return UNCERTAIN_MESSAGE
    errors = [message_text(message) for message in results if getattr(message, "status", "success") == "error"]
    resolve_pending_action(session_id, processing["decision"] or "approve", error_message="\n".join(errors) or None)
    return None


async def process_user_message(session_data, user_message, emit=None, booking_action=None):
    config = graph_config(session_data)
    try:
        async with session_lock(config["configurable"].get("thread_id")):
            if WEB_APP_AVAILABLE and await asyncio.to_thread(get_pending_action, session_data["session_id"]):
                if booking_action:
                    return "当前已有待审批操作，请先批准或拒绝，再调整预订内容。"
                from backend.app.services.readonly_chat import process_readonly_query
                return await process_readonly_query(session_data, user_message, emit=emit)
            previous = await asyncio.to_thread(multi_agentic_graph.get_state, config)
            if WEB_APP_AVAILABLE:
                blocked = recover_processing_action(session_data["session_id"], previous)
                if blocked:
                    return blocked
            if sensitive_node(previous):
                return await save_graph_approval(session_data, previous, emit)
            # 模型回复失败后先恢复尚未完成的节点，避免从 START 重跑已执行工具。
            if getattr(previous, "next", ()):
                await asyncio.to_thread(multi_agentic_graph.invoke, None, config)
                previous = await asyncio.to_thread(multi_agentic_graph.get_state, config)
                if sensitive_node(previous):
                    return await save_graph_approval(session_data, previous, emit)
            if booking_action:
                from backend.app.services.travel_actions import handle_booking_action
                return await handle_booking_action(session_data, previous, config, booking_action, emit)
            seen = {message.id for message in previous.values.get("messages", [])}
            answer = ""
            if WEB_APP_AVAILABLE:
                add_operation_log(session_data["session_id"], {"type": "user_input", "title": "用户消息", "content": user_message})
            async for state in message_events(user_message, config, emit):
                for message in state.get("messages", []):
                    if message.id in seen:
                        continue
                    seen.add(message.id)
                    if isinstance(message, AIMessage) and message_text(message):
                        answer = message_text(message)
                        if WEB_APP_AVAILABLE:
                            add_operation_log(session_data["session_id"], {"type": "ai_response", "title": "AI 响应", "content": answer})
            snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
            if sensitive_node(snapshot):
                return await save_graph_approval(session_data, snapshot, emit)
            return answer or "抱歉，我没有理解您的意思。您可以换一种说法吗？"
    except SessionBusyError as error:
        audit_error(error)
        return str(error)
    except ValueError as error:
        audit_error(error)
        return str(error)
    except Exception as error:
        audit_error(error)
        logger.exception("处理用户消息失败")
        if emit is not None:
            raise
        return "处理您的请求时发生了异常错误，请稍后重试。"


async def process_user_decision(session_data, decision, *, summarize=True):
    if not approvals_enabled():
        return APPROVAL_DISABLED_MESSAGE
    if not WEB_APP_AVAILABLE:
        return "当前环境不支持 HITL 功能。"
    decision = decision.lower()
    if decision not in {"approve", "reject"}:
        return "无效的审批决策。"
    config = graph_config(session_data)
    claimed = False
    resolved = False
    execution_started = False
    try:
        async with session_lock(config["configurable"].get("thread_id"), wait_seconds=session_data.get("lock_wait_seconds", 0)):
            expected = session_data.get("expected_request_id")
            if expected:
                current = get_pending_action(session_data["session_id"])
                if not current or current.get("request_id") != expected:
                    return "该审批已处理或已失效。"
            action = claim_pending_action(session_data["session_id"])
            if not action:
                return "未找到待处理操作。"
            claimed = True
            record_action_decision(session_data["session_id"], decision)
            if not action.get("graph_node"):
                return await _process_legacy_decision(session_data, decision, action)
            node = action["graph_node"]
            snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
            calls = action["tool_calls"]
            actual_calls = getattr(snapshot.values.get("messages", [])[-1], "tool_calls", [])
            snapshot_config = (getattr(snapshot, "config", {}) or {}).get("configurable", {})
            if sensitive_node(snapshot) != node or calls != actual_calls or (
                action.get("checkpoint_id") and snapshot_config.get("checkpoint_id") != action["checkpoint_id"]
            ):
                raise ValueError("审批对应的图状态已变化，操作未执行，请重新发起。")
            config["configurable"]["approval_request_id"] = action["request_id"]
            config["configurable"]["approved_booking_snapshots"] = action.get("booking_snapshots", {})
            if decision == "reject":
                messages = [ToolMessage(tool_call_id=call["id"], name=call["name"],
                                        content="用户已拒绝该操作，工具未执行。") for call in calls]
                await asyncio.to_thread(multi_agentic_graph.update_state, config, {"messages": messages}, as_node=node)
            else:
                # 先只执行获批节点并持久化工具结果，再让模型整理，区分业务错误与模型错误。
                execution_started = True
                await asyncio.to_thread(multi_agentic_graph.invoke, None, config, interrupt_after=[node])
            snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
            results = processing_results(snapshot, action)
            if len(results) != len(calls):
                raise RuntimeError("工具结果未完整保存，请核对订单状态。")
            errors = [message_text(message) for message in results if getattr(message, "status", "success") == "error"]
            resolve_pending_action(session_data["session_id"], decision, error_message="\n".join(errors) or None)
            resolved = True
            if not summarize:
                # 网页直接反馈已持久化的执行结果，剩余模型节点由后续对话继续。
                return "\n".join(message_text(message) for message in results)
            prior_ids = {message.id for message in snapshot.values.get("messages", [])}
            try:
                result = await asyncio.to_thread(multi_agentic_graph.invoke, None, config)
                snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
                if sensitive_node(snapshot):
                    return await save_graph_approval(session_data, snapshot)
                answers = [message_text(message) for message in result.get("messages", [])
                           if isinstance(message, AIMessage) and message.id not in prior_ids and message_text(message)]
                return answers[-1] if answers else "\n".join(message_text(message) for message in results)
            except Exception:
                logger.exception("工具结果已保存，但模型回复失败")
                return "工具结果已保存，回复生成暂时失败：\n" + "\n".join(message_text(message) for message in results)
    except SessionBusyError as error:
        return str(error)
    except Exception as error:
        logger.exception("审批恢复失败")
        if claimed and not resolved:
            if execution_started:
                # 执行和检查点不共享事务，未确认结果时保留 processing，禁止重放不明确的远端写操作。
                return UNCERTAIN_MESSAGE
            resolve_pending_action(session_data["session_id"], decision, error_message=str(error))
        return f"审批处理失败：{error}"


async def _process_legacy_decision(session_data: Dict[str, Any], decision: str, pending_action=None) -> str:
    """
    处理用户对待处理操作的决策（批准/拒绝）。

    Args:
        session_data (Dict[str, Any]): 会话数据，包含配置项（thread_id、passenger_id）。
        decision (str): 用户的决策（'approve' 或 'reject'）。

    Returns:
        str: 处理决策后返回的 AI 响应消息。
    """
    if not approvals_enabled():
        return APPROVAL_DISABLED_MESSAGE

    if not WEB_APP_AVAILABLE:
        return "当前环境不支持 HITL 功能。"
    
    # 从 session_data 中提取配置
    config = session_data.get("config", {})
    # 确保配置格式符合 LangGraph 要求
    langgraph_config = {"configurable": config}
    
    # 用于跟踪已处理的消息 ID，避免重复
    printed_message_ids = set()
    result_message = ""
    
    try:
        # 原子领取待处理操作，避免 Web 和飞书重复批准。
        pending_action = pending_action or claim_pending_action(session_data["session_id"])
        if not pending_action:
            return "未找到待处理操作。"
        
        # 将用户决策写入操作日志
        add_operation_log(session_data["session_id"], {
            "type": "user_input",
            "title": "用户决策",
            "content": f"用户已对该操作执行{decision.lower()}处理"
        })
        
        # 获取待处理操作中的工具调用
        tool_calls = pending_action.get("tool_calls", [])
        
        normalized_decision = decision.lower()
        execution_error = None

        if normalized_decision == "approve":
            # 对于批准操作，直接执行工具
            # 这里采用简化实现，实际项目中可以执行真实工具并返回结果
            for index, tool_call in enumerate(tool_calls):
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                # 同一次审批重试复用请求标识，不影响用户再次购买相同产品。
                request_key = f"{session_data['session_id']}:{pending_action.get('request_id', '')}:{tool_call.get('id', index)}"
                langgraph_config = {"configurable": {
                    **config, "order_request_id": hashlib.sha256(request_key.encode()).hexdigest(),
                }}
                if pending_action.get('booking_snapshots'):
                    langgraph_config['configurable'].update(order_tool_call_id=tool_call.get('id'),
                        approved_booking_snapshots=pending_action['booking_snapshots'])
                result = None
                
                # 导入并执行对应工具
                try:
                    from backend.app.admin.runtime import check_tool_enabled, execute_mcp_approved
                    check_tool_enabled(tool_name, pending_action.get("agent_id"))
                    if tool_name.startswith("mcp-"):
                        result = await execute_mcp_approved(tool_name, tool_args)
                        result_message = f"MCP 工具执行完成：{result}"
                    elif tool_name == "update_hotel":
                        from backend.app.agents.tools.hotels import update_hotel
                        # 异步函数使用 ainvoke
                        result = await update_hotel.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"酒店修改成功：{result}"
                    elif tool_name == "book_hotel":
                        from backend.app.agents.tools.hotels import book_hotel
                        # 异步函数使用 ainvoke
                        result = await book_hotel.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"酒店预订成功：{result}"
                    elif tool_name == "cancel_hotel":
                        from backend.app.agents.tools.hotels import cancel_hotel
                        # 异步函数使用 ainvoke
                        result = await cancel_hotel.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"酒店取消成功：{result}"
                    elif tool_name == "update_car_rental":
                        from backend.app.agents.tools.cars import update_car_rental
                        # 异步函数使用 ainvoke
                        result = await update_car_rental.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"租车信息修改成功：{result}"
                    elif tool_name == "book_car_rental":
                        from backend.app.agents.tools.cars import book_car_rental
                        # 异步函数使用 ainvoke
                        result = await book_car_rental.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"租车预订成功：{result}"
                    elif tool_name == "cancel_car_rental":
                        from backend.app.agents.tools.cars import cancel_car_rental
                        # 异步函数使用 ainvoke
                        result = await cancel_car_rental.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"租车取消成功：{result}"
                    elif tool_name == "book_excursion":
                        from backend.app.agents.tools.excursions import book_excursion
                        # 异步函数使用 ainvoke
                        result = await book_excursion.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"行程预订成功：{result}"
                    elif tool_name == "update_excursion":
                        from backend.app.agents.tools.excursions import update_excursion
                        # 异步函数使用 ainvoke
                        result = await update_excursion.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"行程修改成功：{result}"
                    elif tool_name == "cancel_excursion":
                        from backend.app.agents.tools.excursions import cancel_excursion
                        # 异步函数使用 ainvoke
                        result = await cancel_excursion.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"行程取消成功：{result}"
                    elif tool_name == "book_flight":
                        from backend.app.agents.tools.flights import book_flight
                        result = await book_flight.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"航班预订成功：{result}"
                    elif tool_name == "update_ticket_to_new_flight":
                        from backend.app.agents.tools.flights import update_ticket_to_new_flight
                        # 异步函数使用 ainvoke
                        result = await update_ticket_to_new_flight.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"航班改签成功：{result}"
                    elif tool_name == "cancel_ticket":
                        from backend.app.agents.tools.flights import cancel_ticket
                        # 异步函数使用 ainvoke
                        result = await cancel_ticket.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"航班取消成功：{result}"
                    elif tool_name == "retry_order_booking":
                        from backend.app.agents.tools.orders import retry_order_booking
                        result = await retry_order_booking.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"订单重试成功：{result}"
                    else:
                        from backend.app.admin.catalog import builtin_tools
                        target = builtin_tools().get(tool_name)
                        if target is None:
                            raise ValueError(f"审批处理器不支持工具 {tool_name}，操作未执行。")
                        result = await target.ainvoke(tool_args, config=langgraph_config)
                        result_message = f"工具执行完成：{result}"
                    
                    # 将工具执行结果写入操作日志
                    add_operation_log(session_data["session_id"], {
                        "type": "tool_result",
                        "title": f"{tool_name} 结果",
                        "content": result if result is not None else result_message
                    })
                    
                except Exception as e:
                    error_msg = f"执行 {tool_name} 时出错：{str(e)}"
                    result_message = error_msg
                    execution_error = error_msg
                    add_operation_log(session_data["session_id"], {
                        "type": "error",
                        "title": f"{tool_name} 执行错误",
                        "content": error_msg
                    })
        else:  # reject
            # 对于拒绝操作，直接告知用户
            result_message = "操作已被用户取消。"
            # 将取消操作写入日志
            add_operation_log(session_data["session_id"], {
                "type": "system_message",
                "title": "操作已取消",
                "content": "用户拒绝了敏感操作"
            })
        
        resolve_pending_action(
            session_data["session_id"],
            normalized_decision,
            error_message=execution_error,
        )
        
        # 返回结果消息
        if result_message:
            return result_message
        else:
            return "操作处理成功。"
            
    except Exception as e:
        logger.error(f"处理用户决策时发生错误：{e}")
        # 将错误写入操作日志
        add_operation_log(session_data["session_id"], {
            "type": "error",
            "title": "决策处理错误",
            "content": str(e)
        })
        # 即使发生错误，也将数据库审批状态标记为失败。
        try:
            resolve_pending_action(
                session_data["session_id"],
                decision.lower(),
                error_message=str(e),
            )
        except Exception:
            pass
        return "处理您的决策时发生了异常错误，请稍后重试。"




