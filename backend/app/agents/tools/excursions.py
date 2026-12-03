from datetime import date, datetime
from typing import Dict, List

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.services.order_service import (
    create_trip_order,
    update_trip_order,
)


def get_passenger_id(config: RunnableConfig) -> str:
    passenger_id = config.get("configurable", {}).get("passenger_id")
    if not passenger_id:
        raise ValueError("未配置乘机人 ID。")
    return passenger_id


@tool
def search_trip_recommendations(query: str, limit: int = 2) -> List[Dict]:
    """当前产品库暂不支持行程产品搜索，返回空结果。"""
    return []


@tool
async def book_excursion(
    recommendation_id: int,
    *,
    config: RunnableConfig,
) -> str:
    """行程预订兼容入口，当前产品库不支持该操作。"""
    return create_trip_order(recommendation_id, get_passenger_id(config))


@tool
async def update_excursion(
    order_id: int,
    visit_date: date | datetime,
    participant_count: int = 1,
    *,
    config: RunnableConfig,
) -> str:
    """行程修改兼容入口，当前产品库不支持该操作。"""
    return update_trip_order(
        order_id,
        get_passenger_id(config),
        visit_date,
        participant_count,
    )


@tool
async def cancel_excursion(order_id: int, *, config: RunnableConfig) -> str:
    """行程取消兼容入口，当前产品库不支持该操作。"""
    raise ValueError("当前产品库暂不支持行程订单取消。")
