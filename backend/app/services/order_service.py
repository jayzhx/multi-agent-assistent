import hashlib
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


# 订单确认只代表本地业务确认，航班是否出票由独立票务状态表示。
ORDER_PENDING = 1
ORDER_PROCESSING = 2
ORDER_CONFIRMED = 3
ORDER_CANCELLED = 4
ORDER_FAILED = 5
ACTIVE_STATUSES = (ORDER_PENDING, ORDER_PROCESSING, ORDER_CONFIRMED)


def get_user_by_passenger_id(cursor, passenger_id: str) -> Dict[str, Any]:
    try:
        user_id = int(str(passenger_id).removeprefix('user-'))
    except (TypeError, ValueError) as error:
        raise ValueError('当前用户标识无效，请重新登录。') from error
    cursor.execute('SELECT id, username FROM users WHERE id = %s', (user_id,))
    user = cursor.fetchone()
    if user is None:
        raise ValueError('当前用户不存在，请重新登录。')
    return {'id': user[0], 'username': user[1], 'passenger_id': f'user-{user[0]}'}


def get_product(cursor, product_type: str, product_id: int, *, for_update: bool = True) -> Dict[str, Any]:
    cursor.execute(
        '''SELECT id, name, price, attributes FROM products
           WHERE product_type = %s AND id = %s AND active = TRUE''' + (' FOR UPDATE' if for_update else ''),
        (product_type, product_id),
    )
    product = cursor.fetchone()
    if product is None:
        raise ValueError(f'未找到可下单的 {product_type} 产品 {product_id}。')
    if product[2] <= 0:
        raise ValueError(f'{product_type} 产品 {product_id} 尚未配置价格。')
    return {'id': product[0], 'name': product[1], 'unit_price': product[2], 'attributes': product[3]}


def normalize_date(value: Optional[Union[datetime, date, str]], fallback: date) -> date:
    if value is None:
        return fallback
    if isinstance(value, str):
        return date.fromisoformat(value)
    return value.date() if isinstance(value, datetime) else value


def resolve_service_dates(start_value, end_value, stored_start, stored_end) -> tuple[date, date]:
    tomorrow = date.today() + timedelta(days=1)
    stored_start_date = normalize_date(stored_start, tomorrow)
    default_start = stored_start_date if stored_start_date >= date.today() else tomorrow
    start_date = normalize_date(start_value, default_start)
    stored_end_date = normalize_date(stored_end, start_date + timedelta(days=1))
    default_end = stored_end_date if stored_end_date > start_date else start_date + timedelta(days=1)
    return start_date, normalize_date(end_value, default_end)


def to_utc_datetime(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def build_order_identifiers(order_type: str, user_id: int, key_parts: List[Any], idempotency_key: str | None = None) -> Dict[str, str]:
    # 同次提交重试复用请求标识，未传请求标识时允许重新购买相同产品。
    request_key = idempotency_key if idempotency_key is not None else uuid.uuid4().hex
    digest = hashlib.sha256(str(request_key).encode('utf-8')).hexdigest()
    return {
        'order_no': f"ORD-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:10].upper()}",
        'idempotency_key': f'{order_type}:{user_id}:{digest}',
    }


def create_common_order(cursor, *, user_id, product, order_type, total_amount,
                        service_start_at, service_end_at, key_parts, idempotency_key=None):
    identifiers = build_order_identifiers(order_type, user_id, key_parts, idempotency_key)
    cursor.execute(
        '''INSERT INTO orders (order_no, user_id, order_type, total_amount, status,
                               idempotency_key, service_start_at, service_end_at, confirmed_time)
           VALUES (%s, %s, %s, %s, 3, %s, %s, %s, CURRENT_TIMESTAMP)
           ON CONFLICT (user_id, idempotency_key) DO NOTHING
           RETURNING id, order_no, status''',
        (identifiers['order_no'], user_id, order_type, total_amount,
         identifiers['idempotency_key'], service_start_at, service_end_at),
    )
    row = cursor.fetchone()
    if row is not None:
        return {'id': row[0], 'order_no': row[1], 'status': row[2], 'created': True}
    cursor.execute('''SELECT id, order_no, status, service_start_at, service_end_at, total_amount FROM orders
                      WHERE user_id = %s AND idempotency_key = %s''',
                   (user_id, identifiers['idempotency_key']))
    row = cursor.fetchone()
    cursor.execute(f'SELECT {order_type}_product_id FROM {order_type}_orders WHERE order_id = %s', (row[0],))
    detail = cursor.fetchone()
    if (detail is None or detail[0] != product['id']
            or row[3] != service_start_at or row[4] != service_end_at or row[5] != total_amount):
        raise ValueError('同一请求标识不能用于不同的订单内容。')
    return {'id': row[0], 'order_no': row[1], 'status': row[2], 'created': False}


def ensure_available(cursor, order_type, product_id, start_at, end_at, order_id):
    # 当前产品没有库存数量字段，酒店和车辆维持单产品日期互斥；调用前须锁定产品行。
    start_column, end_column = ('checkin_date', 'checkout_date') if order_type == 'hotel' else ('pickup_at', 'return_at')
    cursor.execute(
        f'''SELECT EXISTS (SELECT 1 FROM {order_type}_orders detail
            JOIN orders o ON o.id = detail.order_id
            WHERE detail.{order_type}_product_id = %s AND o.status IN (1, 2, 3)
              AND detail.{start_column} < %s AND detail.{end_column} > %s
              AND o.id <> %s)''',
        (product_id, end_at, start_at, order_id),
    )
    if cursor.fetchone()[0]:
        label = '酒店' if order_type == 'hotel' else '租车'
        raise ValueError(f'该{label}产品已被预订（所选日期冲突）。')


def order_created_message(order, label):
    prefix = f'{label}订单创建成功' if order['created'] else '订单已存在'
    suffix = '，尚未出票' if label == '航班' else ''
    status_label = {1: '待处理', 2: '处理中', 3: '已确认', 4: '已取消', 5: '失败'}[order['status']]
    return f"{prefix}：订单号 {order['order_no']}，订单{status_label}{suffix}。"


def create_flight_order(flight_id: int, passenger_id: str, idempotency_key: str | None = None) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            product = get_product(cursor, 'flight', flight_id)
            cursor.execute('''SELECT flight_no, departure_airport, arrival_airport,
                              scheduled_departure, scheduled_arrival
                              FROM flight_products WHERE product_id = %s''', (product['id'],))
            flight = cursor.fetchone()
            if flight is None:
                raise ValueError(f'未找到航班 {flight_id}。')
            order = create_common_order(cursor, user_id=user['id'], product=product, order_type='flight',
                total_amount=product['unit_price'], service_start_at=flight[3], service_end_at=flight[4],
                key_parts=[flight_id], idempotency_key=idempotency_key)
            if order['created']:
                cursor.execute('''INSERT INTO flight_orders
                    (order_id, flight_product_id, passenger_name, flight_no, departure_airport,
                     arrival_airport, departure_at, arrival_at, ticket_status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending')''',
                    (order['id'], product['id'], user['username'], *flight))
    return order_created_message(order, '航班')


def create_hotel_order(hotel_id: int, passenger_id: str, checkin_date=None, checkout_date=None,
                       idempotency_key: str | None = None) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            product = get_product(cursor, 'hotel', hotel_id)
            cursor.execute('SELECT checkin_date, checkout_date, room_type FROM hotel_products WHERE product_id = %s', (product['id'],))
            hotel = cursor.fetchone()
            if hotel is None:
                raise ValueError(f'未找到酒店 {hotel_id}。')
            start_date, end_date = resolve_service_dates(checkin_date, checkout_date, hotel[0], hotel[1])
            if end_date <= start_date:
                raise ValueError('酒店退房日期必须晚于入住日期。')
            total_amount = product['unit_price'] * (end_date - start_date).days
            order = create_common_order(cursor, user_id=user['id'], product=product, order_type='hotel',
                total_amount=total_amount, service_start_at=to_utc_datetime(start_date), service_end_at=to_utc_datetime(end_date),
                key_parts=[hotel_id, start_date, end_date], idempotency_key=idempotency_key)
            if order['created']:
                ensure_available(cursor, 'hotel', product['id'], start_date, end_date, order['id'])
                cursor.execute('''INSERT INTO hotel_orders (order_id, hotel_product_id, hotel_name, room_type,
                    checkin_date, checkout_date, guest_names, unit_price, total_amount)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                    (order['id'], product['id'], product['name'], hotel[2], start_date, end_date,
                     Jsonb([user['username']]), product['unit_price'], total_amount))
    return order_created_message(order, '酒店')


def create_car_order(rental_id: int, passenger_id: str, start_date=None, end_date=None,
                     idempotency_key: str | None = None) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            product = get_product(cursor, 'car', rental_id)
            cursor.execute('SELECT location FROM car_products WHERE product_id = %s', (product['id'],))
            rental = cursor.fetchone()
            if rental is None:
                raise ValueError(f'未找到租车产品 {rental_id}。')
            pickup_date, return_date = resolve_service_dates(start_date, end_date, None, None)
            if return_date <= pickup_date:
                raise ValueError('还车日期必须晚于取车日期。')
            pickup_at, return_at = to_utc_datetime(pickup_date), to_utc_datetime(return_date)
            days = (return_date - pickup_date).days
            total_amount = product['unit_price'] * days
            order = create_common_order(cursor, user_id=user['id'], product=product, order_type='car',
                total_amount=total_amount, service_start_at=pickup_at, service_end_at=return_at,
                key_parts=[rental_id, pickup_date, return_date], idempotency_key=idempotency_key)
            if order['created']:
                ensure_available(cursor, 'car', product['id'], pickup_at, return_at, order['id'])
                cursor.execute('''INSERT INTO car_orders (order_id, car_product_id, product_name, pickup_location,
                    return_location, pickup_at, return_at, driver_name, day_counts, unit_price, total_amount)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                    (order['id'], product['id'], product['name'], rental[0], rental[0], pickup_at,
                     return_at, user['username'], days, product['unit_price'], total_amount))
    return order_created_message(order, '租车')


def create_trip_order(recommendation_id: int, passenger_id: str) -> str:
    raise ValueError('当前产品库暂不支持行程预订，请选择航班、酒店或租车。')


def update_trip_order(order_id: int, passenger_id: str, visit_date, participant_count: int = 1) -> str:
    raise ValueError('当前产品库暂不支持行程订单修改。')


def retry_supplier_order(order_id: int, passenger_id: str) -> str:
    raise ValueError('当前系统仅管理本地订单，暂不支持供应商下单重试。')


class SupplierBookingError(RuntimeError):
    # 保留异常类型供现有调用方兼容，当前业务不再调用供应商。
    pass


def serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value.isoformat() if hasattr(value, 'isoformat') else value


def get_order_for_update(cursor, order_id: int, user_id: int) -> Dict[str, Any]:
    cursor.execute('''SELECT id, order_no, order_type, status FROM orders
                      WHERE id = %s AND user_id = %s FOR UPDATE''', (order_id, user_id))
    row = cursor.fetchone()
    if row is None:
        raise ValueError('订单不存在或不属于当前用户。')
    return dict(zip(('id', 'order_no', 'order_type', 'status'), row))


def require_confirmed_order(order, order_type):
    if order['order_type'] != order_type:
        raise ValueError('订单类型不匹配。')
    if order['status'] != ORDER_CONFIRMED:
        raise ValueError('仅已确认订单可修改。')


def cancel_order(order_id: int, passenger_id: str) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            if order['status'] == ORDER_CANCELLED:
                return f"订单 {order['order_no']} 已成功取消。"
            if order['status'] not in ACTIVE_STATUSES:
                raise ValueError('当前订单状态不可取消。')
            if order['order_type'] == 'flight':
                cursor.execute('SELECT ticket_status FROM flight_orders WHERE order_id = %s', (order_id,))
                ticket = cursor.fetchone()
                if ticket and ticket[0] == 'issued':
                    raise ValueError('已出票订单需通过实际出票渠道办理退票。')
                cursor.execute("UPDATE flight_orders SET ticket_status = 'cancelled' WHERE order_id = %s", (order_id,))
            cursor.execute('''UPDATE orders SET status = 4, cancelled_time = CURRENT_TIMESTAMP,
                              updated_time = CURRENT_TIMESTAMP WHERE id = %s''', (order_id,))
    return f"订单 {order['order_no']} 已成功取消。"


def update_hotel_order(order_id: int, passenger_id: str, checkin_date, checkout_date) -> str:
    start_date, end_date = normalize_date(checkin_date, date.today()), normalize_date(checkout_date, date.today())
    if end_date <= start_date:
        raise ValueError('酒店退房日期必须晚于入住日期。')
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            require_confirmed_order(order, 'hotel')
            cursor.execute('SELECT hotel_product_id, unit_price, room_count FROM hotel_orders WHERE order_id = %s', (order_id,))
            detail = cursor.fetchone()
            if detail is None:
                raise ValueError('酒店订单明细不存在。')
            cursor.execute('SELECT id FROM products WHERE id = %s FOR UPDATE', (detail[0],))
            ensure_available(cursor, 'hotel', detail[0], start_date, end_date, order_id)
            total_amount = detail[1] * detail[2] * (end_date - start_date).days
            cursor.execute('''UPDATE hotel_orders SET checkin_date = %s, checkout_date = %s,
                              total_amount = %s WHERE order_id = %s''', (start_date, end_date, total_amount, order_id))
            update_order_dates(cursor, order_id, to_utc_datetime(start_date), to_utc_datetime(end_date), total_amount)
    return f"酒店订单 {order['order_no']} 已成功修改。"


def update_car_order(order_id: int, passenger_id: str, start_date, end_date) -> str:
    pickup_date, return_date = normalize_date(start_date, date.today()), normalize_date(end_date, date.today())
    if return_date <= pickup_date:
        raise ValueError('还车日期必须晚于取车日期。')
    pickup_at, return_at = to_utc_datetime(pickup_date), to_utc_datetime(return_date)
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            require_confirmed_order(order, 'car')
            cursor.execute('SELECT car_product_id, unit_price FROM car_orders WHERE order_id = %s', (order_id,))
            detail = cursor.fetchone()
            if detail is None:
                raise ValueError('租车订单明细不存在。')
            cursor.execute('SELECT id FROM products WHERE id = %s FOR UPDATE', (detail[0],))
            ensure_available(cursor, 'car', detail[0], pickup_at, return_at, order_id)
            days = (return_date - pickup_date).days
            total_amount = detail[1] * days
            cursor.execute('''UPDATE car_orders SET pickup_at = %s, return_at = %s, day_counts = %s,
                              total_amount = %s WHERE order_id = %s''', (pickup_at, return_at, days, total_amount, order_id))
            update_order_dates(cursor, order_id, pickup_at, return_at, total_amount)
    return f"租车订单 {order['order_no']} 已成功修改。"


def update_order_dates(cursor, order_id, start_at, end_at, total_amount):
    cursor.execute('''UPDATE orders SET service_start_at = %s, service_end_at = %s, total_amount = %s,
                      updated_time = CURRENT_TIMESTAMP WHERE id = %s''', (start_at, end_at, total_amount, order_id))


def update_flight_order(order_id: int, passenger_id: str, new_flight_id: int) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            require_confirmed_order(order, 'flight')
            cursor.execute('SELECT ticket_status FROM flight_orders WHERE order_id = %s', (order_id,))
            detail = cursor.fetchone()
            if detail is None:
                raise ValueError('航班订单明细不存在。')
            if detail[0] == 'issued':
                raise ValueError('已出票订单需通过实际出票渠道办理改签。')
            product = get_product(cursor, 'flight', new_flight_id)
            cursor.execute('''SELECT flight_no, departure_airport, arrival_airport, scheduled_departure,
                              scheduled_arrival FROM flight_products WHERE product_id = %s''', (product['id'],))
            flight = cursor.fetchone()
            if flight is None:
                raise ValueError(f'未找到航班 {new_flight_id}。')
            cursor.execute('''UPDATE flight_orders SET flight_product_id = %s, flight_no = %s,
                              departure_airport = %s, arrival_airport = %s, departure_at = %s,
                              arrival_at = %s, ticket_status = 'pending', seat_no = NULL WHERE order_id = %s''',
                           (product['id'], *flight, order_id))
            update_order_dates(cursor, order_id, flight[3], flight[4], product['unit_price'])
    return f"航班订单 {order['order_no']} 已成功修改，尚未出票。"


def list_user_orders(user_id: int) -> List[Dict[str, Any]]:
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT * FROM orders WHERE user_id = %s ORDER BY created_time DESC, id DESC', (user_id,))
            rows = cursor.fetchall()
    return [{key: serialize_value(value) for key, value in row.items()} for row in rows]


def query_user_orders(user_id: int, *, status: Optional[int] = None, order_type: Optional[str] = None,
                      page: int = 1, page_size: int = 10) -> Dict[str, Any]:
    page, page_size = max(page, 1), min(max(page_size, 1), 50)
    conditions, params = ['user_id = %s'], [user_id]
    if status is not None:
        try:
            status = int(status)
        except (TypeError, ValueError) as error:
            raise ValueError('订单状态必须是 1 到 5 的数字。') from error
        if status not in (1, 2, 3, 4, 5):
            raise ValueError('订单状态必须是 1 到 5 的数字。')
        conditions.append('status = %s')
        params.append(status)
    if order_type:
        if order_type not in ('flight', 'hotel', 'car'):
            raise ValueError('不支持的订单类型。')
        conditions.append('order_type = %s')
        params.append(order_type)
    where_clause = ' AND '.join(conditions)
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute(f'SELECT COUNT(*) AS total FROM orders WHERE {where_clause}', params)
            total = cursor.fetchone()['total']
            cursor.execute(f'''SELECT * FROM orders WHERE {where_clause}
                              ORDER BY created_time DESC, id DESC LIMIT %s OFFSET %s''',
                           [*params, page_size, (page - 1) * page_size])
            rows = cursor.fetchall()
    return {'items': [{key: serialize_value(value) for key, value in row.items()} for row in rows],
            'total': total, 'page': page, 'page_size': page_size}


def get_order_detail(user_id: int, order_id: int) -> Dict[str, Any]:
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT * FROM orders WHERE id = %s AND user_id = %s', (order_id, user_id))
            order = cursor.fetchone()
            if order is None:
                raise ValueError('订单不存在或不属于当前用户。')
            if order['order_type'] not in ('flight', 'hotel', 'car'):
                raise ValueError('不支持的订单类型。')
            cursor.execute(f"SELECT * FROM {order['order_type']}_orders WHERE order_id = %s", (order_id,))
            detail = cursor.fetchone()
    result = {key: serialize_value(value) for key, value in order.items()}
    result['detail'] = {key: serialize_value(value) for key, value in detail.items()} if detail else None
    return result
