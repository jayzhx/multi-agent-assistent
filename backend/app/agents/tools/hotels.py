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
def search_local_hotels(
    query: str,
    limit: int = 2,
    location: Optional[str] = None,
    checkin_date: Optional[str] = None,
    checkout_date: Optional[str] = None,
    room_count: int = 1,
    adult_count: int = 1,
    child_count: int = 0,
    hotel_name: Optional[str] = None,
    room_type: Optional[str] = None,
    max_price: Optional[float] = None,
) -> List[Dict]:
    """查询本地目录模拟报价，非美团实时价。预订查询传入住/退房日期、地点和数量，返回产品 id、每间每晚 price 和整单 total_amount。hotel_name/room_type 严格筛选指定酒店/房型；max_price 为每间每晚预算。选定并确认后用 id 调用 book_hotel，仍须审批。"""
    if checkin_date or checkout_date:
        from backend.app.services.local_hotel_quotes import search_local_hotel_quotes
        return search_local_hotel_quotes(location=location, checkin_date=checkin_date,
            checkout_date=checkout_date, room_count=room_count, adult_count=adult_count,
            child_count=child_count, limit=limit, hotel_name=hotel_name, room_type=room_type,
            max_price=max_price)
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
                      AND p.price > 0
                      AND COALESCE(p.attributes->>'source', '') NOT IN ('meituan', 'rolling')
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
            "source": "local_catalog",
            "is_simulated": True,
            "quote_notice": "本地目录模拟报价，预订前需补齐入住、退房日期核对总额。",
            "chunk": payload["content"],
            "similarity": result.score,
        })
        if len(hotels) >= limit:
            break
    return hotels


@tool(response_format="content_and_artifact")
def search_hotels(query: str, limit: int = 5, location: Optional[str] = None,
                  checkin_date: Optional[str] = None, checkout_date: Optional[str] = None,
                  room_count: int = 1, adult_count: int = 1, child_count: int = 0,
                  child_ages: Optional[List[int]] = None, hotel_name: Optional[str] = None,
                  place: Optional[str] = None, place_type: Optional[str] = None,
                  max_price: Optional[float] = None,
                  *, config: RunnableConfig):
    """通过 Rolling MCP 查询酒店及房型。必须传明确入住/退房日期；place 按“深圳 中国”（城市）或“龙华区 深圳”（区/县）填写，place_type 为城市、区/县、酒店等对应类型。adult_count、child_count 为每间房人数，儿童还须传 child_ages 年龄数组；room_count 为房间数。返回候选编号，选房型后 prepare_travel_booking，再审批创建本地模拟订单。max_price 为每晚预算。"""
    from .travel import query_results_sync
    return query_results_sync('hotel', {'query': query, 'limit': limit, 'location': location,
        'checkin_date': checkin_date, 'checkout_date': checkout_date,
        'room_count': room_count, 'adult_count': adult_count, 'child_count': child_count,
        'child_ages': child_ages, 'hotel_name': hotel_name, 'place': place,
        'place_type': place_type, 'max_price': max_price}, config)


@tool
async def book_hotel(
    hotel_id: int,
    checkin_date: date,
    checkout_date: date,
    room_count: int = 1,
    adult_count: int = 1,
    child_count: int = 0,
    guest_names: Optional[List[str]] = None,
    draft_id: Optional[str] = None,
    draft_revision: Optional[int] = None,
    *,
    config: RunnableConfig,
) -> str:
    """按用户指定的入住、退房日期（YYYY-MM-DD）创建酒店订单；退房日期为入住日期加住宿晚数，缺少日期时先询问用户。"""
    from .travel import approved_snapshot
    return create_hotel_order(
        hotel_id,
        get_passenger_id(config),
        checkin_date,
        checkout_date,
        idempotency_key=config.get("configurable", {}).get("order_request_id"),
        room_count=room_count, adult_count=adult_count, child_count=child_count,
        guest_names=guest_names, booking_snapshot=approved_snapshot(config, draft_id, draft_revision),
    )


@tool
async def update_hotel(
    order_id: int,
    checkin_date: Union[datetime, date],
    checkout_date: Union[datetime, date],
    room_count: Optional[int] = None,
    adult_count: Optional[int] = None,
    child_count: Optional[int] = None,
    guest_names: Optional[List[str]] = None,
    draft_id: Optional[str] = None,
    draft_revision: Optional[int] = None,
    *,
    config: RunnableConfig,
) -> str:
    """根据正式订单 ID 修改当前用户的酒店入住日期。"""
    from .travel import approved_snapshot
    return update_hotel_order(
        order_id,
        get_passenger_id(config),
        checkin_date,
        checkout_date,
        room_count=room_count, adult_count=adult_count, child_count=child_count,
        guest_names=guest_names, booking_snapshot=approved_snapshot(config, draft_id, draft_revision),
    )


@tool
async def cancel_hotel(order_id: int, *, config: RunnableConfig) -> str:
    """根据正式订单 ID 取消当前用户的酒店订单。"""
    return cancel_order(order_id, get_passenger_id(config))
