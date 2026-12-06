"""火车、高铁查询及本地模拟订单操作。"""

from typing import List, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.services.order_service import create_train_order, update_train_order, cancel_order
from .hotels import get_passenger_id
from .travel import approved_snapshot, query_results_sync


@tool(response_format='content_and_artifact')
def search_trains(query: str, departure: str, arrival: str, departure_date: str,
                  seat_type: str = '二等座', passenger_count: int = 1, *, config: RunnableConfig):
    """通过美团查询高铁和火车。必须传入出发站/城市、到达站/城市及 YYYY-MM-DD 日期；返回候选编号供 prepare_travel_booking 选择。"""
    return query_results_sync('train', {'query': query, 'departure': departure, 'arrival': arrival,
        'departure_date': departure_date, 'seat_type': seat_type, 'passenger_count': passenger_count}, config)


@tool
async def book_train(train_id: int, passengers: Optional[List[str]] = None, draft_id: Optional[str] = None,
                      draft_revision: Optional[int] = None, *, config: RunnableConfig) -> str:
    """根据已确认草稿创建当前用户的多人火车本地模拟订单，必须先通过审批，不代表真实出票。"""
    return create_train_order(train_id, get_passenger_id(config),
        idempotency_key=config.get('configurable', {}).get('order_request_id'), passengers=passengers,
        booking_snapshot=approved_snapshot(config, draft_id, draft_revision))


@tool
async def update_train(order_id: int, new_train_id: int, passengers: Optional[List[str]] = None,
                       draft_id: Optional[str] = None, draft_revision: Optional[int] = None,
                       *, config: RunnableConfig) -> str:
    """使用正式订单编号将本地火车模拟订单全单改签到已选新班次，需重新审批。"""
    return update_train_order(order_id, get_passenger_id(config), new_train_id, passengers=passengers,
        booking_snapshot=approved_snapshot(config, draft_id, draft_revision))


@tool
async def cancel_train(order_id: int, *, config: RunnableConfig) -> str:
    """通过正式订单编号取消当前用户的本地火车模拟订单，需审批。"""
    return cancel_order(order_id, get_passenger_id(config))
