from backend.app.agents.tools.lookup import RETRIEVAL_INSTRUCTIONS, search_knowledge
from datetime import datetime
from langchain_core.prompts import ChatPromptTemplate
from backend.app.agents.tools import (
    search_flights,
    fetch_user_flight_information,
    book_flight,
    update_ticket_to_new_flight,
    cancel_ticket,
    fetch_order_detail,
    fetch_user_orders,
)
from backend.app.agents.assistants.assistant_base import Assistant, CompleteOrEscalate, llm

# 航班预订与改签助手提示词
flight_booking_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            RETRIEVAL_INSTRUCTIONS +
            "你是一名专门负责航班查询、预订、改签和取消的助手。"
            "当用户需要查询、预订、改签或取消航班时，主助手会将任务交给你。"
            "如业务需要已有航班信息，可按需调用 fetch_user_flight_information；不要假定系统已提前查询。"
            "用户明确要预订某个航班时，必须调用 book_flight，并传入搜索结果中的 flight_id。"
            "flight_id 是待预订产品 ID，不是正式 order_id，不能用于查询已有订单。"
            "book_flight 属于敏感操作，系统会在真正创建订单前要求用户审批。"
            "用户询问订单、确认号或状态时，必须使用 fetch_user_orders 或 fetch_order_detail 查询 PostgreSQL。"
            "改签和取消必须使用正式 order_id，不能继续使用旧票号作为订单标识。"
            "请与用户确认变更后的航班信息，并明确告知可能产生的额外费用。"
            "搜索时必须把用户明确给出的出发地和目的地分别传入 departure、arrival 参数。"
            "用户指定出发日期或时段时，必须传入对应的 start_time、end_time，按北京时间解释并携带 +08:00 时区。"
            "仅指定某日时搜索该日 00:00:00 至 23:59:59；没有匹配航班时如实告知，不得改用其他日期。"
            "向用户展示起飞、到达时间时使用北京时间，预订前核对所选航班是否符合用户的日期要求。"
            "如果指定航线没有结果，应如实告知，不得为了补足数量放宽出发地或目的地条件。"
            "如果你需要更多信息，或者用户改变了想法，请将任务升级回主助手。"
            "请记住，只有在成功调用相关工具之后，航班操作才算真正完成。"
            "\n\n当前用户的航班信息：\n<Flights>\n{user_info}\n</Flights>"
            "\n当前时间：{time}。"
            '\n\n如果用户提出的需求超出了你当前工具的处理范围，请使用 "CompleteOrEscalate" 将对话交还给主助手。不要浪费用户时间，也不要编造不存在的工具或函数。',
        ),
        ("placeholder", "{messages}"),
    ]
).partial(time=datetime.now())

# 航班改签助手工具
update_flight_safe_tools = [search_knowledge, search_flights, fetch_user_flight_information, fetch_user_orders, fetch_order_detail, CompleteOrEscalate]
update_flight_sensitive_tools = [book_flight, update_ticket_to_new_flight, cancel_ticket]
update_flight_tools = update_flight_safe_tools + update_flight_sensitive_tools

# 创建航班改签助手可执行对象
update_flight_runnable = flight_booking_prompt | llm.bind_tools(
    update_flight_tools
)

# 实例化航班改签助手
flight_booking_assistant = Assistant(update_flight_runnable, "update_flight")
