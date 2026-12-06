from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict

from backend.app.db.database import get_connection
from backend.app.services.order_service import (
    get_product,
    hotel_terms,
    resolve_service_dates,
)


CHINA_TIME = timezone(timedelta(hours=8))


TOOL_LABELS = {
    "book_train": "高铁票预订", "update_train": "火车全单改签", "cancel_train": "取消火车订单",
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
    "train": "火车高铁",
    "flight": "航班",
    "hotel": "酒店",
    "car": "租车",
    "trip": "行程",
}

STATUS_LABELS = {
    1: "待处理",
    2: "处理中",
    3: "已确认",
    4: "已取消",
    5: "失败",
}


def format_amount(amount, currency: str = "CNY") -> str:
    return f"人民币 {amount:.2f} 元"


def format_datetime(value: Any) -> str:
    if isinstance(value, str) and len(value) > 10 and value[4:5] == '-' and value[7:8] == '-':
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            pass
    if isinstance(value, datetime):
        # 审批统一使用北京时间，与国内产品导入约定一致。
        if value.tzinfo is not None:
            value = value.astimezone(CHINA_TIME)
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "未指定")


def join_summary(parts: list[str]) -> str:
    return "｜".join(part for part in parts if part)


def build_detail(
    tool_name: str,
    fields: list[tuple[str, Any]],
    *,
    editable_dates: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    detail = {
        "action_type": tool_name,
        "title": TOOL_LABELS.get(tool_name, tool_name),
        "fields": [
            {"label": label, "value": format_datetime(value)}
            for label, value in fields
        ],
    }
    if editable_dates:
        detail["editable_dates"] = editable_dates
    return detail


def build_booking_detail(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            if tool_name == "book_flight":
                product_id = int(args["flight_id"])
                product = get_product(cursor, "flight", product_id, for_update=False)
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
                    ("票务", "订单确认后仍需实际出票"),
                    ("预计金额", format_amount(product["unit_price"])),
                    ("航班产品ID", product_id),
                ])

            if tool_name == "book_hotel":
                product_id = int(args["hotel_id"])
                product = get_product(cursor, "hotel", product_id, for_update=False)
                cursor.execute(
                    """
                    SELECT p.name, hp.location, hp.checkin_date,
                           hp.checkout_date, hp.room_type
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
                _, _, _, total_amount, _, _, room_count, adults, children, guests = hotel_terms(
                    None, checkin_date, checkout_date, product['unit_price'], args.get('room_count', 1),
                    args.get('adult_count', 1), args.get('child_count', 0), args.get('guest_names') or [])
                return build_detail(tool_name, [
                    ("订单性质", "本地目录模拟订单，不代表真实锁房或付款"),
                    ("酒店", hotel[0]),
                    ("地点", hotel[1]),
                    ("房型", hotel[4]),
                    ("入住", checkin_date),
                    ("退房", checkout_date),
                    ("住宿", f"{nights}晚"),
                    ("房间数", room_count),
                    ("成人人数", adults),
                    ("儿童人数", children),
                    ("入住人", '、'.join(guests)),
                    ("每间每晚", format_amount(product['unit_price'])),
                    ("预计金额", format_amount(total_amount)),
                    ("酒店产品ID", product_id),
                ], editable_dates={
                    "start_date": checkin_date.isoformat(),
                    "end_date": checkout_date.isoformat(),
                    "start_label": "入住日期",
                    "end_label": "退房日期",
                    "duration_label": "住宿晚数",
                    # 日期编辑器按整单每日金额计算，需计入全部房间。
                    "unit_price": float(product["unit_price"] * room_count),
                })

            if tool_name == "book_car_rental":
                product_id = int(args["rental_id"])
                product = get_product(cursor, "car", product_id, for_update=False)
                cursor.execute(
                    """
                    SELECT p.name, cp.location, cp.vehicle_class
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
                    None,
                    None,
                )
                days = max((end_date - start_date).days, 1)
                vehicle = " ".join(str(value) for value in (rental[0], rental[2]) if value)
                return build_detail(tool_name, [
                    ("车辆", vehicle),
                    ("取还地点", rental[1]),
                    ("取车", start_date),
                    ("还车", end_date),
                    ("租期", f"{days}天"),
                    ("预计金额", format_amount(product["unit_price"] * days)),
                    ("车辆产品ID", product_id),
                ], editable_dates={
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "start_label": "取车日期",
                    "end_label": "还车日期",
                    "duration_label": "租车天数",
                    "unit_price": float(product["unit_price"]),
                })

            raise ValueError("当前产品库暂不支持行程预订。")


def build_order_operation_detail(tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    order_id = args.get("order_id")
    if order_id is None:
        return build_fallback_detail(tool_name, args)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT order_no, order_type, total_amount,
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
        ("当前状态", STATUS_LABELS.get(order[3], order[3])),
        ("服务时间", f"{format_datetime(order[4])} 至 {format_datetime(order[5])}"),
        ("订单金额", format_amount(order[2])),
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
        snapshot = action.get("booking_snapshots", {}).get(tool_call.get("id"))
        if snapshot:
            from decimal import Decimal
            from backend.app.services.travel_quotes import validate_booking_snapshot
            validate_booking_snapshot(snapshot, user_id=snapshot['user_id'],
                product_type=snapshot['product_type'], product_id=snapshot['product_id'])
            product_type = snapshot['product_type']
            fields = [('订单性质', {'train': '高铁票', 'flight': '机票', 'hotel': '酒店住宿'}[product_type]),
                      ('所选产品', snapshot['title']), ('查询时间', snapshot['queried_at'])]
            if snapshot['source'] == 'rolling':
                fields += [('报价来源', 'Rolling MCP'), ('计价说明', snapshot.get('quote_notice', '按 Rolling 房型均价计算本地模拟金额'))]
            if snapshot['product_type'] == 'hotel':
                fields += [('酒店', snapshot.get('hotel_name')), ('房型套餐', snapshot.get('room_type')),
                           ('入住', snapshot['checkin_date']), ('退房', snapshot['checkout_date']),
                           ('房间数', snapshot['room_count']),
                           ('每间成人人数' if snapshot['source'] == 'rolling' else '成人人数', snapshot['adult_count']),
                           ('每间儿童人数' if snapshot['source'] == 'rolling' else '儿童人数', snapshot['child_count']),
                           ('入住人', '、'.join(snapshot['guest_names']))]
            else:
                train = product_type == 'train'
                fields += [('出发', snapshot['service_start_at']), ('到达', snapshot['service_end_at']),
                           ('乘车人' if train else '乘机人', '、'.join(snapshot['passengers'])),
                           ('人数', len(snapshot['passengers'])),
                           ('座席' if train else '舱位', snapshot.get('cabin_class') or snapshot.get('seat_type'))]
                if snapshot.get('passenger_phones'):
                    fields.append(('联系方式', '；'.join(f'{name}：{phone}' for name, phone in
                                  zip(snapshot['passengers'], snapshot['passenger_phones']))))
            fields += [('单价（每间每晚）' if product_type == 'hotel' else '单价（每人）', format_amount(Decimal(snapshot['unit_price']))),
                       ('总额', format_amount(Decimal(snapshot['total_amount'])))]
            if args.get('order_id'):
                fields.append(('原订单ID', args['order_id']))
            details.append(build_detail(tool_name, fields))
            continue
        if tool_name in {
            "book_flight",
            "book_train",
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
