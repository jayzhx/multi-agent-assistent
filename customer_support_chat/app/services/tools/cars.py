from datetime import date, datetime
from typing import Dict, List, Optional, Union

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from customer_support_chat.app.core.database import get_connection
from customer_support_chat.app.services.order_service import (
    cancel_order,
    create_car_order,
    update_car_order,
)
from customer_support_chat.app.services.utils import normalize_location_keyword
from vectorizer.app.vectordb.vectordb import VectorDB


cars_vectordb = VectorDB(table_name="car_products", collection_name="car_rentals_collection")


def get_passenger_id(config: RunnableConfig) -> str:
    passenger_id = config.get("configurable", {}).get("passenger_id")
    if not passenger_id:
        raise ValueError("未配置乘机人 ID。")
    return passenger_id


@tool
def search_car_rentals(
    query: str,
    limit: int = 2,
    location: Optional[str] = None,
) -> List[Dict]:
    """搜索租车；提供 location 时只返回匹配城市或行政区的车辆。"""
    search_results = cars_vectordb.search(query, limit=max(limit * 10, 20))
    location_keyword = normalize_location_keyword(location) if location else None
    rentals = []
    for result in search_results:
        payload = result.payload
        payload_id = int(payload.get("product_id") or payload["id"])
        with get_connection() as conn:
            with conn.cursor() as cursor:
                sql = """
                    SELECT p.id, p.name, cp.location, cp.price_tier,
                           cp.default_start_date, cp.default_end_date,
                           EXISTS (
                               SELECT 1
                               FROM car_orders detail
                               JOIN orders o ON o.id = detail.order_id
                               WHERE detail.car_product_id = p.id
                                 AND o.status IN ('pending', 'processing', 'confirmed')
                           ) AS booked,
                           p.base_amount_minor, p.currency
                    FROM products p
                    JOIN car_products cp ON cp.product_id = p.id
                    WHERE p.product_type = 'car'
                      AND p.active = TRUE
                      AND (p.id = %s OR p.external_product_id = %s)
                """
                params = [payload_id, f"legacy-car-{payload_id}"]
                if location_keyword:
                    sql += " AND cp.location ILIKE %s"
                    params.append(f"%{location_keyword}%")
                sql += " ORDER BY CASE WHEN p.id = %s THEN 0 ELSE 1 END LIMIT 1"
                params.append(payload_id)
                cursor.execute(sql, params)
                rental = cursor.fetchone()
        if rental is None:
            continue
        rentals.append({
            "id": rental[0],
            "name": rental[1],
            "location": rental[2],
            "price_tier": rental[3],
            "start_date": rental[4],
            "end_date": rental[5],
            "booked": rental[6],
            "amount_minor": rental[7],
            "currency": rental[8],
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(rentals) >= limit:
            break
    return rentals


@tool
async def book_car_rental(rental_id: int, *, config: RunnableConfig) -> str:
    """根据车辆产品 ID 创建当前用户的正式订单。"""
    return create_car_order(rental_id, get_passenger_id(config))


@tool
async def update_car_rental(
    order_id: int,
    start_date: Union[datetime, date],
    end_date: Union[datetime, date],
    *,
    config: RunnableConfig,
) -> str:
    """根据正式订单 ID 修改当前用户的租车日期。"""
    return update_car_order(
        order_id,
        get_passenger_id(config),
        start_date,
        end_date,
    )


@tool
async def cancel_car_rental(order_id: int, *, config: RunnableConfig) -> str:
    """根据正式订单 ID 取消当前用户的租车订单。"""
    return cancel_order(order_id, get_passenger_id(config))
