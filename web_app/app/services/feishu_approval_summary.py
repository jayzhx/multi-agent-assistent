from datetime import date, datetime, timedelta
from typing import Any, Dict

from customer_support_chat.app.core.database import get_connection
from customer_support_chat.app.services.order_service import (
    get_product,
    resolve_service_dates,
)


TOOL_LABELS = {
    "book_flight": "航班预订",
    "book_hotel": "酒店预订",
    "book_car_rental": "租车预订",
    "book_excursion": "行程预订",
    "update_ticket_to_new_flight": "航班改签",
    "update_hotel": "酒店日期修改",
    "update_car_rental": "租车日期修改",
    "update_excursion": "行程修改",
    "cancel_ticket": "取消航班订单",
    "cancel_hotel": "取消酒店订单",
    "cancel_car_rental": "取消租车订单",
    "cancel_excursion": "取消行程订单",
    "retry_order_booking": "重试供应商下单",
}

ARGUMENT_LABELS = {
    "order_id": "订单ID",
    "new_flight_id": "新航班产品ID",
    "checkin_date": "新入住日期",
    "checkout_date": "新退房日期",
    "start_date": "新开始日期",
    "end_date": "新结束日期",
    "visit_date": "新出行日期",
    "participant_count": "参与人数",
}

ORDER_TYPE_LABELS = {
    "flight": "航班",
    "hotel": "酒店",
    "car": "租车",
    "trip": "行程",
}

STATUS_LABELS = {
    "pending": "待处理",
    "processing": "处理中",
    "confirmed": "已确认",
    "cancelled": "已取消",
    "failed": "失败",
}


def format_amount(amount_minor: int, currency: str) -> str:
    amount = amount_minor / 100
    if currency == "CNY":
        return f"人民币 {amount:.2f} 元"
    return f"{currency} {amount:.2f}"


def format_datetime(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "未指定")


def normalize_date(value: Any, fallback: date) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            pass
    return fallback


def join_summary(parts: list[str]) -> str:
    return "｜".join(part for part in parts if part)


def build_detail(tool_name: str, fields: list[tuple[str, Any]]) -> Dict[str, Any]:
    return {
        "action_type": tool_name,
        "title": TOOL_LABELS.get(tool_name, tool_name),
        "fields": [
            {"label": label, "value": format_datetime(value)}
            for label, value in fields
        ],
    }


def build_booking_detail(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            if tool_name == "book_flight":
                product_id = int(args["flight_id"])
                product = get_product(cursor, "flight", product_id)
                cursor.execute(
                    """
                    SELECT flight_no, departure_airport, arrival_airport,
                           scheduled_departure, scheduled_arrival
                    FROM flight_products WHERE product_id = %s
                    """,
                    (product["id"],),
                )
                flight = cursor.fetchone()
                if flight is None:
                    raise ValueError("航班产品不存在。")
                return build_detail(tool_name, [
                    ("航班", flight[0]),
                    ("航线", f"{flight[1]} 至 {flight[2]}"),
                    ("起飞", flight[3]),
                    ("到达", flight[4]),
                    ("舱位", "经济舱"),
                    ("预计金额", format_amount(product["unit_amount_minor"], product["currency"])),
                    ("航班产品ID", product_id),
                ])

            if tool_name == "book_hotel":
                product_id = int(args["hotel_id"])
                product = get_product(cursor, "hotel", product_id)
                cursor.execute(
                    """
                    SELECT p.name, hp.location, hp.default_checkin_date,
                           hp.default_checkout_date, hp.room_type
                    FROM products p
                    JOIN hotel_products hp ON hp.product_id = p.id
                    WHERE p.id = %s
                    """,
                    (product["id"],),
                )
                hotel = cursor.fetchone()
                if hotel is None:
                    raise ValueError("酒店产品不存在。")
                checkin_date, checkout_date = resolve_service_dates(
                    args.get("checkin_date"),
                    args.get("checkout_date"),
                    hotel[2],
                    hotel[3],
                )
                nights = max((checkout_date - checkin_date).days, 1)
                return build_detail(tool_name, [
                    ("酒店", hotel[0]),
                    ("地点", hotel[1]),
                    ("房型", hotel[4]),
                    ("入住", checkin_date),
                    ("退房", checkout_date),
                    ("住宿", f"{nights}晚"),
                    ("预计金额", format_amount(product["unit_amount_minor"] * nights, product["currency"])),
                    ("酒店产品ID", product_id),
                ])

            if tool_name == "book_car_rental":
                product_id = int(args["rental_id"])
                product = get_product(cursor, "car", product_id)
                cursor.execute(
                    """
                    SELECT p.name, cp.location, cp.default_start_date,
                           cp.default_end_date, cp.vehicle_class, cp.brand, cp.model
                    FROM products p
                    JOIN car_products cp ON cp.product_id = p.id
                    WHERE p.id = %s
                    """,
                    (product["id"],),
                )
                rental = cursor.fetchone()
                if rental is None:
                    raise ValueError("租车产品不存在。")
                start_date, end_date = resolve_service_dates(
                    args.get("start_date"),
                    args.get("end_date"),
                    rental[2],
                    rental[3],
                )
                days = max((end_date - start_date).days, 1)
                vehicle = " ".join(
                    str(value) for value in (rental[5], rental[6], rental[4]) if value
                ) or rental[0]
                return build_detail(tool_name, [
                    ("车辆", vehicle),
                    ("取还地点", rental[1]),
                    ("取车", start_date),
                    ("还车", end_date),
                    ("租期", f"{days}天"),
                    ("预计金额", format_amount(product["unit_amount_minor"] * days, product["currency"])),
                    ("车辆产品ID", product_id),
                ])

            product_id = int(args["recommendation_id"])
            product = get_product(cursor, "trip", product_id)
            cursor.execute(
                """
                SELECT p.name, tp.location, tp.details, tp.duration_minutes
                FROM products p
                JOIN trip_products tp ON tp.product_id = p.id
                WHERE p.id = %s
                """,
                (product["id"],),
            )
            trip = cursor.fetchone()
            if trip is None:
                raise ValueError("行程产品不存在。")
            visit_date = normalize_date(
                args.get("visit_date"),
                date.today() + timedelta(days=1),
            )
            participant_count = max(int(args.get("participant_count", 1)), 1)
            duration = f"{trip[3]}分钟" if trip[3] else "以产品说明为准"
            return build_detail(tool_name, [
                ("行程", trip[0]),
                ("地点", trip[1]),
                ("日期", visit_date),
                ("人数", f"{participant_count}人"),
                ("时长", duration),
                ("预计金额", format_amount(product["unit_amount_minor"] * participant_count, product["currency"])),
                ("行程产品ID", product_id),
            ])


def build_order_operation_detail(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    order_id = args.get("order_id")
    if order_id is None:
        return build_fallback_detail(tool_name, args)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT order_no, order_type, total_amount_minor, currency,
                       status, service_start_at, service_end_at
                FROM orders WHERE id = %s
                """,
                (order_id,),
            )
            order = cursor.fetchone()
    if order is None:
        return build_fallback_detail(tool_name, args)

    changes = [
        (ARGUMENT_LABELS.get(key, key), value)
        for key, value in args.items()
        if key != "order_id"
    ]
    return build_detail(tool_name, [
        ("订单号", order[0]),
        ("订单类型", ORDER_TYPE_LABELS.get(order[1], order[1])),
        ("当前状态", STATUS_LABELS.get(order[4], order[4])),
        ("服务时间", f"{format_datetime(order[5])} 至 {format_datetime(order[6])}"),
        ("订单金额", format_amount(order[2], order[3])),
        *changes,
    ])


def build_fallback_detail(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    fields = [
        (ARGUMENT_LABELS.get(key, key), value)
        for key, value in args.items()
    ]
    return build_detail(tool_name, fields)


def build_approval_details(action: Dict[str, Any]) -> list[Dict[str, Any]]:
    details = []
    for tool_call in action.get("tool_calls") or []:
        tool_name = str(tool_call.get("name") or "未知操作")
        args = tool_call.get("args") or {}
        if tool_name in {
            "book_flight",
            "book_hotel",
            "book_car_rental",
            "book_excursion",
        }:
            details.append(build_booking_detail(tool_name, args))
        elif tool_name in TOOL_LABELS:
            details.append(build_order_operation_detail(tool_name, args))
        else:
            details.append(build_fallback_detail(tool_name, args))
    return details


def summarize_detail(detail: Dict[str, Any]) -> str:
    return join_summary([
        f"审批事项：{detail['title']}",
        *[
            f"{field['label']}：{field['value']}"
            for field in detail["fields"]
        ],
    ])


def summarize_approval_details(details: list[Dict[str, Any]]) -> str:
    summaries = [summarize_detail(detail) for detail in details]
    return "；".join(summaries) or "审批事项：旅行订单操作"


def summarize_action(action: Dict[str, Any]) -> str:
    return summarize_approval_details(build_approval_details(action))
