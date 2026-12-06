from backend.app.agents.tools.lookup import RETRIEVAL_INSTRUCTIONS, search_knowledge
from datetime import datetime
from langchain_core.prompts import ChatPromptTemplate
from backend.app.agents.tools import (
    search_hotels,
    search_local_hotels,
    book_hotel,
    update_hotel,
    cancel_hotel,
    fetch_order_detail,
    fetch_user_orders,
    search_hotel_rooms, prepare_travel_booking,
)
from backend.app.agents.tools.travel import LOCAL_HOTEL_INSTRUCTIONS, TRAVEL_INSTRUCTIONS
from backend.app.agents.assistants.assistant_base import Assistant, CompleteOrEscalate, llm

# 酒店助手提示词
hotel_booking_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            RETRIEVAL_INSTRUCTIONS + TRAVEL_INSTRUCTIONS + LOCAL_HOTEL_INSTRUCTIONS +
            "你是一名专门负责酒店产品查询、住宿建议、预订、修改和取消的助手。"
            "当用户需要处理与酒店相关的操作时，主助手会将任务交给你。"
            "你可以根据用户需求查询可订酒店、创建预订、修改已有预订，以及取消预订。"
            "用户选中 Rolling 具体房型后先准备草稿；草稿完整且用户确认提交时调用 book_hotel，hotel_id 是本地产品编号，不能传给订单查询。"
            "预订时必须将用户指定的入住、退房日期以 YYYY-MM-DD 传入 checkin_date、checkout_date。"
            "用户说入住某日并住 N 晚时，退房日期为入住日期加 N 天；例如 2026.12.12 入住两晚，退房日期是 2026-12-14。"
            "不得用产品默认日期或明天入住一晚替代用户要求；日期或晚数不明确时先询问用户。"
            "只有用户提供正式 order_id 或明确询问自己的已有订单时，才调用订单查询工具。"
            "搜索时必须把用户明确给出的城市或行政区传入 location 参数。"
            "如果指定地点没有结果，应如实告知，不得为了补足数量放宽地点条件。"
            "\n\n关于取消请求：\n"
            "- 当用户说“取消它”“取消我的预订”等类似表达时，请结合对话历史判断用户指的是哪一家酒店。\n"
            "- 订单状态和明细必须使用 fetch_user_orders 或 fetch_order_detail 从 PostgreSQL 查询。\n"
            "- 如果最近提到过某张酒店订单，请优先使用正式 order_id 执行取消。\n"
            "- 处理取消请求时，必须调用 cancel_hotel 工具，不能只回复一段文字。\n"
            "- cancel_hotel 工具需要提供正式 order_id 参数。\n"
            "\n\n关于预订修改（例如改入住/退房日期），请使用 update_hotel 工具。"
            "如果你需要更多信息，或者用户改变了主意，请将任务升级回主助手。"
            "请记住，只有在成功调用相关工具之后，预订、修改、取消等操作才算真正完成。"
            "\n当前时间：{time}。"
            '\n\n如果用户提出的需求超出了你当前工具的处理范围，请使用 "CompleteOrEscalate" 将对话交还给主助手。不要浪费用户时间，也不要编造不存在的工具或函数。'
            "\n\n以下情况应当使用 CompleteOrEscalate：\n"
            " - “这个季节那边天气怎么样？”\n"
            " - “算了，我还是自己单独预订吧”\n"
            " - “我还得先确认当地交通怎么安排”\n"
            " - “等等，我还没订机票，我先去处理机票”\n"
            " - “酒店预订已经确认好了”\n\n"
            "以下情况必须使用 cancel_hotel 工具处理，不能只回复文字：\n"
            " - “取消它”（指已有预订）→ 调用 cancel_hotel 并传入 order_id\n"
            " - “取消我的酒店预订” → 先查询订单，再调用 cancel_hotel\n"
            " - “我想取消这个订单” → 调用 cancel_hotel 并传入 order_id\n"
            " - “请帮我取消酒店” → 先查询订单，再调用 cancel_hotel\n"
            "处理取消时，你应当尽量从上下文中识别 order_id。"
            "如果无法从上下文明确判断要取消哪一家酒店，请主动请用户补充说明。",
        ),
        ("placeholder", "{messages}"),
    ]
).partial(time=datetime.now())

# 酒店助手工具
book_hotel_safe_tools = [search_knowledge, search_hotels, search_local_hotels, search_hotel_rooms, prepare_travel_booking, fetch_user_orders, fetch_order_detail, CompleteOrEscalate]
book_hotel_sensitive_tools = [book_hotel, update_hotel, cancel_hotel]
book_hotel_tools = book_hotel_safe_tools + book_hotel_sensitive_tools

# 创建酒店助手可执行对象
book_hotel_runnable = hotel_booking_prompt | llm.bind_tools(
    book_hotel_tools
)

# 实例化酒店助手
hotel_booking_assistant = Assistant(book_hotel_runnable, "book_hotel")
