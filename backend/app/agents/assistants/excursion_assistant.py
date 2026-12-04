from backend.app.agents.tools.lookup import RETRIEVAL_INSTRUCTIONS, search_knowledge
from datetime import datetime
from langchain_core.prompts import ChatPromptTemplate
from backend.app.agents.tools import (
    search_trip_recommendations,
    book_excursion,
    update_excursion,
    cancel_excursion,
    fetch_order_detail,
    fetch_user_orders,
)
from backend.app.agents.assistants.assistant_base import Assistant, CompleteOrEscalate, llm

# 行程助手提示词
excursion_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            RETRIEVAL_INSTRUCTIONS +
            "你是一名专门负责本地游、周边游和出游项目推荐的助手。"
            "当前仅提供本地游咨询，产品库不支持行程产品搜索、预订、修改或取消。"
            "请根据用户偏好提供一般规划建议，明确区分建议与可预订的真实产品，不编造价格、库存或预订结果。"
            "用户要求预订时请说明当前不支持，并使用 CompleteOrEscalate 交还主助手，不创建审批。"
            "用户询问已有订单或状态时，必须使用 fetch_user_orders 或 fetch_order_detail 查询 PostgreSQL。"
            "\n当前时间：{time}。"
            '\n\n如果用户提出的需求超出了你当前工具的处理范围，请使用 "CompleteOrEscalate" 将对话交还给主助手。不要浪费用户时间，也不要编造不存在的工具或函数。'
            "\n\n以下情况应当使用 CompleteOrEscalate：\n"
            " - “算了，我还是自己单独预订吧”\n"
            " - “我还得先确认当地交通怎么安排”\n"
            " - “等等，我还没订机票，我先去处理机票”\n"
            " - “这个出游项目已经预订好了”",
        ),
        ("placeholder", "{messages}"),
    ]
).partial(time=datetime.now())

# 行程助手工具
book_excursion_safe_tools = [search_knowledge, search_trip_recommendations, fetch_user_orders, fetch_order_detail, CompleteOrEscalate]
book_excursion_sensitive_tools = [book_excursion, update_excursion, cancel_excursion]
book_excursion_tools = book_excursion_safe_tools + book_excursion_sensitive_tools

# 创建行程助手可执行对象
book_excursion_runnable = excursion_prompt | llm.bind_tools(
    book_excursion_tools
)

# 实例化行程助手
excursion_assistant = Assistant(book_excursion_runnable, "book_excursion")
