from datetime import date, datetime
from typing import Dict, List, Optional, Union

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.db.database import get_connection
from backend.app.services.order_service import (
    cancel_order,
    create_hotel_order,
    update_hotel_order,
)
from backend.app.core.utils import normalize_location_keyword
from backend.app.rag.vectordb.vectordb import VectorDB


hotels_vectordb = VectorDB(table_name="hotel_products", collection_name="hotels_collection")


def get_passenger_id(config: RunnableConfig) -> str:
    passenger_id = config.get("configurable", {}).get("passenger_id")
    if not passenger_id:
        raise ValueError("未配置乘机人 ID。")
    return passenger_id


@tool
def search_hotels(
    query: str,
    limit: int = 2,
    location: Optional[str] = None,
) -> List[Dict]:
    """搜索酒店；提供 location 时只返回匹配城市或行政区的住宿。"""
    search_results = hotels_vectordb.search(query, limit=max(limit * 10, 20))
    location_keyword = normalize_location_keyword(location) if location else None
    hotels = []
    for result in search_results:
        payload = result.payload
        payload_id = int(payload.get("product_id") or payload["id"])
        with get_connection() as conn:
            with conn.cursor() as cursor:
                sql = """
                    SELECT p.id, p.name, hp.location, hp.room_type,
                           hp.checkin_date, hp.checkout_date,
                           EXISTS (
                               SELECT 1
                               FROM hotel_orders detail
                               JOIN orders o ON o.id = detail.order_id
                               WHERE detail.hotel_product_id = p.id
                                 AND o.status IN (1, 2, 3)
                           ) AS booked,
                           p.price
                    FROM products p
                    JOIN hotel_products hp ON hp.product_id = p.id
                    WHERE p.product_type = 'hotel'
                      AND p.active = TRUE
                      AND p.id = %s
                """
                params = [payload_id]
                if location_keyword:
                    sql += " AND hp.location ILIKE %s"
                    params.append(f"%{location_keyword}%")
                sql += " LIMIT 1"
                cursor.execute(sql, params)
                hotel = cursor.fetchone()
        if hotel is None:
            continue
        hotels.append({
            "id": hotel[0],
            "name": hotel[1],
            "location": hotel[2],
            "room_type": hotel[3],
            "checkin_date": hotel[4],
            "checkout_date": hotel[5],
            "booked": hotel[6],
            "price": float(hotel[7]),
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(hotels) >= limit:
            break
    return hotels


@tool
async def book_hotel(
    hotel_id: int,
    checkin_date: date,
    checkout_date: date,
    *,
    config: RunnableConfig,
) -> str:
    """按用户指定的入住、退房日期（YYYY-MM-DD）创建酒店订单；退房日期为入住日期加住宿晚数，缺少日期时先询问用户。"""
    return create_hotel_order(
        hotel_id,
        get_passenger_id(config),
        checkin_date,
        checkout_date,
        idempotency_key=config.get("configurable", {}).get("order_request_id"),
    )


@tool
async def update_hotel(
    order_id: int,
    checkin_date: Union[datetime, date],
    checkout_date: Union[datetime, date],
    *,
    config: RunnableConfig,
) -> str:
    """根据正式订单 ID 修改当前用户的酒店入住日期。"""
    return update_hotel_order(
        order_id,
        get_passenger_id(config),
        checkin_date,
        checkout_date,
    )


@tool
async def cancel_hotel(order_id: int, *, config: RunnableConfig) -> str:
    """根据正式订单 ID 取消当前用户的酒店订单。"""
    return cancel_order(order_id, get_passenger_id(config))
