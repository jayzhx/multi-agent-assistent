"""统一主助手与业务助手的工具职责边界。"""

PRIMARY_READ_TOOLS = frozenset({"search_faq", "fetch_user_orders", "fetch_order_detail", "fetch_pending_action"})
PRIMARY_DELEGATION_TOOLS = frozenset({
    "ToFlightBookingAssistant", "ToHotelBookingAssistant", "ToBookCarRental", "ToBookExcursion",
})
BUSINESS_AGENTS = frozenset({"update_flight", "book_hotel", "book_car_rental", "book_excursion"})


def agent_tool_allowed(agent_id, tool_name):
    agent_id = (agent_id or "").removeprefix("agent-")
    if agent_id == "primary_assistant":
        return tool_name in PRIMARY_READ_TOOLS or tool_name in PRIMARY_DELEGATION_TOOLS
    if agent_id == "book_excursion":
        return tool_name in {"search_knowledge", "fetch_user_orders", "fetch_order_detail", "CompleteOrEscalate"}
    if tool_name in {"search_trains", "book_train", "update_train", "cancel_train"}:
        return agent_id == "update_flight"
    if tool_name in {"search_hotel_rooms", "search_local_hotels"}:
        return agent_id == "book_hotel"
    if tool_name == "prepare_travel_booking":
        return agent_id in {"update_flight", "book_hotel"}
    if tool_name == "search_knowledge":
        return agent_id in BUSINESS_AGENTS
    return True
