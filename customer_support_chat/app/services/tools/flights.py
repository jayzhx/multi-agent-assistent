from vectorizer.app.vectordb.vectordb import VectorDB
from customer_support_chat.app.core.database import get_connection
from customer_support_chat.app.services.order_service import (
    cancel_order,
    create_flight_order,
    update_flight_order,
)
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from typing import Optional, List, Dict
from datetime import datetime, timezone

flights_vectordb = VectorDB(table_name="flight_products", collection_name="flights_collection")

AIRPORT_ALIASES = {
    "深圳": "SZX",
    "深圳宝安": "SZX",
    "宝安": "SZX",
    "北京": "PEK",
    "北京首都": "PEK",
    "首都": "PEK",
    "上海": "SHA",
    "上海虹桥": "SHA",
    "虹桥": "SHA",
    "成都": "CTU",
    "成都双流": "CTU",
    "双流": "CTU",
}


def normalize_airport(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    normalized = value.strip().upper()
    for suffix in ("国际机场", "机场", "市"):
        if normalized.endswith(suffix):
            normalized = normalized[:-len(suffix)]
            break
    return AIRPORT_ALIASES.get(normalized, normalized)


def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@tool
def fetch_user_flight_information(*, config: RunnableConfig) -> List[Dict]:
    """获取用户的全部机票信息，以及对应的航班信息和座位分配。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    conn = get_connection()
    cursor = conn.cursor()

    query = """
    SELECT
        fop.ticket_no, fo.booking_reference AS book_ref,
        fos.flight_product_id AS flight_id,
        fos.flight_no, fos.departure_airport, fos.arrival_airport,
        fos.departure_at AS scheduled_departure,
        fos.arrival_at AS scheduled_arrival,
        fop.seat_no, fos.fare_conditions
    FROM orders o
        JOIN users u ON u.id = o.user_id
        JOIN flight_orders fo ON fo.order_id = o.id
        JOIN flight_order_segments fos ON fos.order_id = o.id
        JOIN flight_order_passengers fop ON fop.order_id = o.id
    WHERE u.passenger_id = %s
      AND o.status = 'confirmed'
    """
    cursor.execute(query, (passenger_id,))
    rows = cursor.fetchall()
    column_names = [column[0] for column in cursor.description]
    results = [dict(zip(column_names, row)) for row in rows]

    cursor.close()
    conn.close()

    return results

@tool
def search_flights(
    query: str,
    limit: int = 5,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    departure: Optional[str] = None,
    arrival: Optional[str] = None,
) -> List[Dict]:
    """搜索航班；提供 departure 或 arrival 时严格按机场过滤。"""
    search_results = flights_vectordb.search(query, limit=max(limit, 20))
    departure_airport = normalize_airport(departure)
    arrival_airport = normalize_airport(arrival)

    flights = []
    for result in search_results:
        payload = result.payload
        payload_id = int(payload.get("product_id") or payload["flight_id"])
        with get_connection() as conn:
            with conn.cursor() as cursor:
                sql = """
                    SELECT p.id, fp.flight_no, fp.departure_airport,
                           fp.arrival_airport, fp.scheduled_departure,
                           fp.scheduled_arrival, fp.status, fp.aircraft_code,
                           fp.actual_departure, fp.actual_arrival,
                           p.base_amount_minor, p.currency
                    FROM products p
                    JOIN flight_products fp ON fp.product_id = p.id
                    WHERE p.product_type = 'flight'
                      AND p.active = TRUE
                      AND (p.id = %s OR p.external_product_id = %s)
                """
                params = [payload_id, f"legacy-flight-{payload_id}"]
                if departure_airport:
                    sql += " AND UPPER(fp.departure_airport) = %s"
                    params.append(departure_airport)
                if arrival_airport:
                    sql += " AND UPPER(fp.arrival_airport) = %s"
                    params.append(arrival_airport)
                sql += " ORDER BY CASE WHEN p.id = %s THEN 0 ELSE 1 END LIMIT 1"
                params.append(payload_id)
                cursor.execute(sql, params)
                flight = cursor.fetchone()
        if flight is None:
            continue

        scheduled_departure = normalize_datetime(flight[4])
        if start_time and scheduled_departure < normalize_datetime(start_time):
            continue
        if end_time and scheduled_departure > normalize_datetime(end_time):
            continue

        flights.append({
            "flight_id": flight[0],
            "flight_no": flight[1],
            "departure_airport": flight[2],
            "arrival_airport": flight[3],
            "scheduled_departure": flight[4],
            "scheduled_arrival": flight[5],
            "status": flight[6],
            "aircraft_code": flight[7],
            "actual_departure": flight[8],
            "actual_arrival": flight[9],
            "amount_minor": flight[10],
            "currency": flight[11],
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(flights) >= limit:
            break
    return flights


@tool
async def book_flight(flight_id: int, *, config: RunnableConfig) -> str:
    """根据航班 ID 创建当前登录用户的航班订单。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id")
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")
    return create_flight_order(flight_id, passenger_id)

@tool
async def update_ticket_to_new_flight(
    order_id: int, new_flight_id: int, *, config: RunnableConfig
) -> str:
    """根据正式订单 ID 将当前用户的航班订单改签到新航班。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    return update_flight_order(order_id, passenger_id, new_flight_id)

@tool
async def cancel_ticket(order_id: int, *, config: RunnableConfig) -> str:
    """根据正式订单 ID 取消当前用户的航班订单。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    return cancel_order(order_id, passenger_id)
