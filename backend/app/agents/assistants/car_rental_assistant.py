from backend.app.agents.tools.lookup import RETRIEVAL_INSTRUCTIONS, search_knowledge
from datetime import datetime
from langchain_core.prompts import ChatPromptTemplate
from backend.app.agents.tools import (
    search_car_rentals,
    book_car_rental,
    update_car_rental,
    cancel_car_rental,
    fetch_order_detail,
    fetch_user_orders,
)
from backend.app.agents.assistants.assistant_base import Assistant, CompleteOrEscalate, llm

# 租车助手提示词
car_rental_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            RETRIEVAL_INSTRUCTIONS +
            "你是一名专门负责租车产品查询、用车建议、预订、修改和取消的助手。"
            "当用户需要查询、预订、修改或取消租车时，主助手会将任务交给你处理。"
            "请根据用户偏好搜索可用的租车方案，并与用户确认预订细节。"
            "用户提供 rental_id 并明确要求预订且取还车日期已确定时，必须立即调用 book_car_rental；rental_id 是产品 ID，不能用于查询已有订单。"
            "预订时必须将用户指定的取车、还车日期以 YYYY-MM-DD 传入 start_date、end_date。"
            "用户说某日取车并租 N 天时，还车日期为取车日期加 N 天；日期或租期不明确时先询问用户，不得默认明天取车或只租一天。"
            "只有用户提供正式 order_id 或明确询问自己的已有订单时，才调用订单查询工具。"
            "用户询问订单或状态时，必须使用 fetch_user_orders 或 fetch_order_detail 查询 PostgreSQL。"
            "修改和取消必须传入正式 order_id，而不是车辆产品 ID。"
            "调用 book_car_rental、update_car_rental 或 cancel_car_rental 后必须立即停止继续调用工具并等待系统审批，不得再调用 CompleteOrEscalate。"
            "搜索时必须把用户明确给出的城市或行政区传入 location 参数。"
            "如果指定地点没有结果，应如实告知，不得为了补足数量放宽地点条件。"
            "如果你需要更多信息，或者用户改变了想法，请将任务升级回主助手。"
            "请记住，只有在成功调用相关工具之后，租车操作才算真正完成。"
            "\n当前时间：{time}。"
            '\n\n如果用户提出的需求超出了你当前工具的处理范围，请使用 "CompleteOrEscalate" 将对话交还给主助手。不要浪费用户时间，也不要编造不存在的工具或函数。'
            "\n\n以下情况应当使用 CompleteOrEscalate：\n"
            " - “这个季节那边天气怎么样？”\n"
            " - “目前有哪些航班可选？”\n"
            " - “算了，我还是自己单独预订吧”\n"
            " - “等等，我还没订机票，我先去处理机票”\n"
            " - “租车已经确认好了”",
        ),
        ("placeholder", "{messages}"),
    ]
).partial(time=datetime.now())

# 租车助手工具
book_car_rental_safe_tools = [search_knowledge, search_car_rentals, fetch_user_orders, fetch_order_detail, CompleteOrEscalate]
book_car_rental_sensitive_tools = [book_car_rental, update_car_rental, cancel_car_rental]
book_car_rental_tools = book_car_rental_safe_tools + book_car_rental_sensitive_tools

# 创建租车助手可执行对象
book_car_rental_runnable = car_rental_prompt | llm.bind_tools(
    book_car_rental_tools
)

# 实例化租车助手
car_rental_assistant = Assistant(book_car_rental_runnable, "book_car_rental")
