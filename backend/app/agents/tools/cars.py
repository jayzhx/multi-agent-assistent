from datetime import date, datetime
from typing import Dict, List, Optional, Union

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.db.database import get_connection
from backend.app.services.order_service import (
    cancel_order,
    create_car_order,
    update_car_order,
)
from backend.app.core.utils import normalize_location_keyword
from backend.app.rag.vectordb.vectordb import VectorDB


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
                    SELECT p.id, p.name, cp.location, cp.vehicle_class,
                           cp.seat_count,
                           EXISTS (
                               SELECT 1
                               FROM car_orders detail
                               JOIN orders o ON o.id = detail.order_id
                               WHERE detail.car_product_id = p.id
                                 AND o.status IN (1, 2, 3)
                           ) AS booked,
                           p.price
                    FROM products p
                    JOIN car_products cp ON cp.product_id = p.id
                    WHERE p.product_type = 'car'
                      AND p.active = TRUE
                      AND p.id = %s
                """
                params = [payload_id]
                if location_keyword:
                    sql += " AND cp.location ILIKE %s"
                    params.append(f"%{location_keyword}%")
                sql += " LIMIT 1"
                cursor.execute(sql, params)
                rental = cursor.fetchone()
        if rental is None:
            continue
        rentals.append({
            "id": rental[0],
            "name": rental[1],
            "location": rental[2],
            "vehicle_class": rental[3],
            "seat_count": rental[4],
            "booked": rental[5],
            "price": float(rental[6]),
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(rentals) >= limit:
            break
    return rentals


@tool
async def book_car_rental(
    rental_id: int,
    start_date: date,
    end_date: date,
    *,
    config: RunnableConfig,
) -> str:
    """按用户指定的取车、还车日期（YYYY-MM-DD）创建租车订单；还车日期为取车日期加租用天数，缺少日期时先询问用户。"""
    return create_car_order(
        rental_id,
        get_passenger_id(config),
        start_date,
        end_date,
        idempotency_key=config.get("configurable", {}).get("order_request_id"),
    )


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
