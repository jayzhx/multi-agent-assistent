from backend.app.rag.vectordb.vectordb import VectorDB
from backend.app.db.database import get_connection
from backend.app.services.order_service import (
    cancel_order,
    create_flight_order,
    update_flight_order,
    get_user_by_passenger_id,
)
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from typing import Optional, List, Dict
from datetime import datetime, timedelta, timezone

flights_vectordb = VectorDB(table_name="flight_products", collection_name="flights_collection")
CHINA_TIME = timezone(timedelta(hours=8))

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
        return value.replace(tzinfo=CHINA_TIME).astimezone(timezone.utc)
    return value.astimezone(timezone.utc)


@tool
def fetch_user_flight_information(*, config: RunnableConfig) -> List[Dict]:
    """获取用户的全部机票信息，以及对应的航班信息和座位分配。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    with get_connection(rows_as_dict=False) as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            cursor.execute(
                """SELECT o.id AS order_id, o.order_no, o.status, fo.flight_product_id AS flight_id,
                          fo.flight_no, fo.departure_airport, fo.arrival_airport,
                          fo.departure_at AS scheduled_departure, fo.arrival_at AS scheduled_arrival,
                          fo.passenger_name, fo.seat_no, fo.ticket_status
                   FROM orders o JOIN flight_orders fo ON fo.order_id = o.id
                   WHERE o.user_id = %s AND o.status = 3 ORDER BY o.created_time DESC""",
                (user['id'],),
            )
            rows = cursor.fetchall()
            column_names = [column[0] for column in cursor.description]
    return [dict(zip(column_names, row)) for row in rows]

@tool
def search_local_flights(
    query: str,
    limit: int = 5,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    departure: Optional[str] = None,
    arrival: Optional[str] = None,
) -> List[Dict]:
    """搜索航班；提供 departure 或 arrival 时严格按机场过滤；指定日期时须传 start_time、end_time，不带时区的时间按北京时间处理。"""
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
                           fp.scheduled_arrival, p.price
                    FROM products p
                    JOIN flight_products fp ON fp.product_id = p.id
                    WHERE p.product_type = 'flight'
                      AND p.active = TRUE
                      AND p.id = %s
                """
                params = [payload_id]
                if departure_airport:
                    sql += " AND UPPER(fp.departure_airport) = %s"
                    params.append(departure_airport)
                if arrival_airport:
                    sql += " AND UPPER(fp.arrival_airport) = %s"
                    params.append(arrival_airport)
                sql += " LIMIT 1"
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
            "price": float(flight[6]),
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(flights) >= limit:
            break
    return flights


@tool(response_format="content_and_artifact")
def search_flights(query: str, limit: int = 5, start_time: Optional[datetime] = None,
                   end_time: Optional[datetime] = None, departure: Optional[str] = None,
                   arrival: Optional[str] = None, departure_date: Optional[str] = None,
                   passenger_count: int = 1, cabin_class: str = "经济舱", *, config: RunnableConfig):
    """通过美团查询真实航班候选。明确传入出发地、目的地及日期；城市可包含多个机场。返回 search_id/candidate_id，选定后调用 prepare_travel_booking，不把候选编号当本地产品编号。"""
    from .travel import query_results_sync
    return query_results_sync('flight', {'query': query, 'departure': departure, 'arrival': arrival,
        'departure_date': departure_date or (start_time.date().isoformat() if start_time else None),
        'start_time': start_time, 'end_time': end_time, 'passenger_count': passenger_count,
        'cabin_class': cabin_class}, config)


@tool
async def book_flight(flight_id: int, passengers: Optional[List[str]] = None,
                      draft_id: Optional[str] = None, draft_revision: Optional[int] = None,
                      *, config: RunnableConfig) -> str:
    """根据航班 ID 创建当前登录用户的航班订单。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id")
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")
    from .travel import approved_snapshot
    return create_flight_order(flight_id, passenger_id, idempotency_key=configuration.get("order_request_id"),
        passengers=passengers, booking_snapshot=approved_snapshot(config, draft_id, draft_revision))

@tool
async def update_ticket_to_new_flight(
    order_id: int, new_flight_id: int, passengers: Optional[List[str]] = None,
    draft_id: Optional[str] = None, draft_revision: Optional[int] = None, *, config: RunnableConfig
) -> str:
    """根据正式订单 ID 将当前用户的航班订单改签到新航班。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    from .travel import approved_snapshot
    return update_flight_order(order_id, passenger_id, new_flight_id, passengers=passengers,
        booking_snapshot=approved_snapshot(config, draft_id, draft_revision))

@tool
async def cancel_ticket(order_id: int, *, config: RunnableConfig) -> str:
    """根据正式订单 ID 取消当前用户的航班订单。"""
    configuration = config.get("configurable", {})
    passenger_id = configuration.get("passenger_id", None)
    if not passenger_id:
        raise ValueError("未配置乘客 ID。")

    return cancel_order(order_id, passenger_id)
