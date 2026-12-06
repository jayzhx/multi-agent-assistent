import hashlib
import json
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Union

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection
from backend.app.services.travel_quotes import validate_booking_snapshot


# 订单确认只代表本地业务确认，航班是否出票由独立票务状态表示。
ORDER_PENDING = 1
ORDER_PROCESSING = 2
ORDER_CONFIRMED = 3
ORDER_CANCELLED = 4
ORDER_FAILED = 5
ACTIVE_STATUSES = (ORDER_PENDING, ORDER_PROCESSING, ORDER_CONFIRMED)
ORDER_TYPES = ('flight', 'hotel', 'car', 'train')
TRANSPORT_LABELS = {'flight': '航班', 'train': '火车'}
CENT = Decimal('0.01')
MAX_AMOUNT = Decimal('9999999999.99')


class _DefaultCount(int):
    """保留公开默认数值，同时区分快照订单中显式提供的计数。"""


DEFAULT_ROOM_COUNT = _DefaultCount(1)
DEFAULT_ADULT_COUNT = _DefaultCount(1)
DEFAULT_CHILD_COUNT = _DefaultCount(0)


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


def get_product(cursor, product_type: str, product_id: int, *, for_update: bool = True,
                require_price: bool = True) -> Dict[str, Any]:
    cursor.execute(
        '''SELECT id, name, price, attributes FROM products
           WHERE product_type = %s AND id = %s AND active = TRUE''' + (' FOR UPDATE' if for_update else ''),
        (product_type, product_id),
    )
    product = cursor.fetchone()
    if product is None:
        raise ValueError(f'未找到可下单的 {product_type} 产品 {product_id}。')
    if require_price and product[2] <= 0:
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


def resolve_snapshot(snapshot, *, user_id, product_type, product_id, attributes):
    if snapshot is not None:
        return validate_booking_snapshot(snapshot, user_id=user_id, product_type=product_type, product_id=product_id)
    if attributes.get('source') in ('meituan', 'rolling'):
        raise ValueError('外部查询产品须先选择有效报价并提交审批。')
    return None


def snapshot_terms(snapshot):
    try:
        start_at = datetime.fromisoformat(snapshot['service_start_at'])
        end_at = datetime.fromisoformat(snapshot['service_end_at'])
        if start_at.utcoffset() is None or end_at.utcoffset() is None or end_at <= start_at:
            raise ValueError
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError('报价快照的服务时间无效，请重新查询。') from error
    return start_at, end_at, snapshot_amount(snapshot, 'unit_price'), snapshot_amount(snapshot, 'total_amount')


def snapshot_amount(snapshot, key):
    try:
        amount = Decimal(str(snapshot[key]))
        if amount.is_finite() and 0 < amount <= MAX_AMOUNT and amount == amount.quantize(CENT):
            return amount
    except (KeyError, InvalidOperation, TypeError):
        pass
    raise ValueError('报价金额须为有效范围内、精确到分的正数。')


def normalize_names(names):
    return [name.strip() if isinstance(name, str) else name for name in names]


def booking_names(names):
    if (not isinstance(names, (list, tuple)) or not names
            or any(not isinstance(name, str) or not name.strip() or len(name.strip()) > 100 for name in names)):
        raise ValueError('请提供有效的乘客或入住人姓名。')
    return normalize_names(names)


def request_names(names):
    return normalize_names(names) if isinstance(names, (list, tuple)) else names


def request_date(value):
    return None if value is None else normalize_date(value, None).isoformat()


def hotel_request_fields(checkin_date, checkout_date, room_count, adult_count, child_count, guest_names):
    return {
        'checkin_date': request_date(checkin_date),
        'checkout_date': request_date(checkout_date),
        'room_count': room_count,
        'adult_count': adult_count,
        'child_count': child_count,
        'guest_names': request_names(guest_names),
    }


def with_hotel_snapshot_fields(fields, snapshot):
    return {
        key: (request_names(snapshot.get(key)) if key == 'guest_names' else snapshot.get(key))
        if value is None or isinstance(value, _DefaultCount) else value
        for key, value in fields.items()
    }


def build_order_identifiers(order_type: str, user_id: int, key_parts: List[Any], idempotency_key: str | None = None) -> Dict[str, str]:
    # 同次提交重试复用请求标识，未传请求标识时允许重新购买相同产品。
    request_key = idempotency_key if idempotency_key is not None else uuid.uuid4().hex
    digest = hashlib.sha256(str(request_key).encode('utf-8')).hexdigest()
    return {
        'order_no': f"ORD-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:10].upper()}",
        'idempotency_key': f'{order_type}:{user_id}:{digest}',
    }


def creation_request_digest(product_id, **fields):
    # 只保存原请求摘要，避免重复持久化审批快照和旅客信息。
    try:
        encoded = json.dumps({'product_id': product_id, **fields}, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError('订单请求包含无效数据。') from error
    return {'sha256': hashlib.sha256(encoded.encode('utf-8')).hexdigest()}


def find_creation_order(cursor, user_id, identifiers):
    cursor.execute('''SELECT id, order_no, status, creation_request, service_start_at, service_end_at,
                             total_amount, booking_snapshot FROM orders
                      WHERE user_id = %s AND idempotency_key = %s''',
                   (user_id, identifiers['idempotency_key']))
    return cursor.fetchone()


def resolve_creation_replay(row, creation_request):
    if row[3] != creation_request:
        raise ValueError('同一请求标识不能用于不同的订单内容。')
    return {'id': row[0], 'order_no': row[1], 'status': row[2], 'created': False}


def find_creation_replay(cursor, user_id, identifiers, idempotency_key, creation_request):
    if idempotency_key is not None:
        row = find_creation_order(cursor, user_id, identifiers)
        if row is not None and row[3] is not None:
            return resolve_creation_replay(row, creation_request)
    return None


def create_common_order(cursor, *, user_id, product, order_type, total_amount,
                        service_start_at, service_end_at, identifiers, creation_request,
                        snapshot=None, request_details=()):
    cursor.execute(
        '''INSERT INTO orders (order_no, user_id, order_type, total_amount, status,
                               idempotency_key, service_start_at, service_end_at, confirmed_time,
                               booking_snapshot, creation_request)
           VALUES (%s, %s, %s, %s, 3, %s, %s, %s, CURRENT_TIMESTAMP, %s, %s)
           ON CONFLICT (user_id, idempotency_key) DO NOTHING
           RETURNING id, order_no, status''',
        (identifiers['order_no'], user_id, order_type, total_amount,
         identifiers['idempotency_key'], service_start_at, service_end_at,
         Jsonb(snapshot) if snapshot else None, Jsonb(creation_request)),
    )
    row = cursor.fetchone()
    if row is not None:
        return {'id': row[0], 'order_no': row[1], 'status': row[2], 'created': True}
    row = find_creation_order(cursor, user_id, identifiers)
    if row[3] is not None:
        return resolve_creation_replay(row, creation_request)
    # 旧订单没有原请求摘要，仍用现存订单信息判断重放。
    columns = [f'{order_type}_product_id']
    if order_type in TRANSPORT_LABELS:
        columns.append('passengers')
    elif order_type == 'hotel':
        columns.extend(('room_count', 'adult_count', 'child_count', 'guest_names'))
    cursor.execute(f"SELECT {', '.join(columns)} FROM {order_type}_orders WHERE order_id = %s", (row[0],))
    detail = cursor.fetchone()
    if detail and request_details:
        detail = (*detail[:-1], request_names(detail[-1]))
    if (detail != (product['id'], *request_details)
            or row[4:] != (service_start_at, service_end_at, total_amount, snapshot)):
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
    suffix = '，尚未出票' if label in TRANSPORT_LABELS.values() else ''
    status_label = {1: '待处理', 2: '处理中', 3: '已确认', 4: '已取消', 5: '失败'}[order['status']]
    return f"{prefix}：订单号 {order['order_no']}，订单{status_label}{suffix}。"


def transport_terms(cursor, transport, product, snapshot, passengers, default_passengers):
    if transport == 'flight':
        cursor.execute('''SELECT flight_no, departure_airport, arrival_airport, scheduled_departure, scheduled_arrival
                          FROM flight_products WHERE product_id = %s''', (product['id'],))
        flight = cursor.fetchone()
        if flight is None:
            raise ValueError(f"未找到航班 {product['id']}。")
        number, departure, arrival, start_at, end_at = flight
        class_name = product['attributes'].get('cabin_class')
        train_type = None
    else:
        cursor.execute('''SELECT train_no, departure_station, arrival_station, scheduled_departure, scheduled_arrival,
                          seat_type, train_type FROM train_products WHERE product_id = %s''', (product['id'],))
        train = cursor.fetchone()
        if train is None:
            raise ValueError(f"未找到火车 {product['id']}。")
        number, departure, arrival, start_at, end_at, class_name, train_type = train
    if snapshot:
        names = booking_names(snapshot.get('passengers'))
        if passengers is not None and booking_names(passengers) != names:
            raise ValueError('乘客与已审批报价不一致。')
        start_at, end_at, unit_price, total_amount = snapshot_terms(snapshot)
        if unit_price * len(names) != total_amount:
            raise ValueError('交通订单报价金额与乘客人数不一致。')
        if transport == 'flight':
            number = snapshot.get('flight_no', number)
            departure = snapshot.get('departure_airport', departure)
            arrival = snapshot.get('arrival_airport', arrival)
            class_name = snapshot.get('cabin_class')
        else:
            number = snapshot.get('train_no', number)
            departure = snapshot.get('departure_station', departure)
            arrival = snapshot.get('arrival_station', arrival)
            class_name = snapshot.get('seat_type') or ''
            train_type = snapshot.get('train_type') or ''
    else:
        names = booking_names(default_passengers if passengers is None else passengers)
        unit_price = product['unit_price']
        total_amount = unit_price * len(names)
    return number, departure, arrival, start_at, end_at, class_name, train_type, names, unit_price, total_amount


def create_transport_order(transport, product_id, passenger_id, idempotency_key, passengers, booking_snapshot):
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            identifiers = build_order_identifiers(transport, user['id'], [product_id], idempotency_key)
            requested_names = passengers
            if requested_names is None and isinstance(booking_snapshot, dict):
                requested_names = booking_snapshot.get('passengers')
            request = creation_request_digest(product_id, passengers=request_names(requested_names),
                                              booking_snapshot=booking_snapshot)
            replay = find_creation_replay(cursor, user['id'], identifiers, idempotency_key, request)
            if replay is not None:
                return order_created_message(replay, TRANSPORT_LABELS[transport])
            product = get_product(cursor, transport, product_id, require_price=booking_snapshot is None)
            snapshot = resolve_snapshot(booking_snapshot, user_id=user['id'], product_type=transport,
                                        product_id=product['id'], attributes=product['attributes'])
            number, departure, arrival, start_at, end_at, class_name, train_type, names, unit_price, total_amount = (
                transport_terms(cursor, transport, product, snapshot, passengers, [user['username']])
            )
            order = create_common_order(cursor, user_id=user['id'], product=product, order_type=transport,
                total_amount=total_amount, service_start_at=start_at, service_end_at=end_at,
                identifiers=identifiers, creation_request=request, snapshot=snapshot, request_details=(names,))
            if not order['created']:
                return order_created_message(order, TRANSPORT_LABELS[transport])
            if transport == 'flight':
                cursor.execute('''INSERT INTO flight_orders
                    (order_id, flight_product_id, passenger_name, flight_no, departure_airport,
                     arrival_airport, departure_at, arrival_at, ticket_status, passengers, cabin_class, unit_price)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s, %s)''',
                    (order['id'], product['id'], names[0], number, departure, arrival, start_at, end_at,
                     Jsonb(names), class_name, unit_price))
            else:
                cursor.execute('''INSERT INTO train_orders
                    (order_id, train_product_id, train_no, train_type, departure_station, arrival_station,
                     departure_at, arrival_at, passengers, seat_type, unit_price, total_amount)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                    (order['id'], product['id'], number, train_type, departure, arrival, start_at, end_at,
                     Jsonb(names), class_name, unit_price, total_amount))
    return order_created_message(order, TRANSPORT_LABELS[transport])


def create_flight_order(flight_id: int, passenger_id: str, idempotency_key: str | None = None, *,
                        passengers=None, booking_snapshot=None) -> str:
    return create_transport_order('flight', flight_id, passenger_id, idempotency_key, passengers, booking_snapshot)


def create_train_order(train_id: int, passenger_id: str, idempotency_key: str | None = None, *,
                       passengers=None, booking_snapshot=None) -> str:
    return create_transport_order('train', train_id, passenger_id, idempotency_key, passengers, booking_snapshot)


def hotel_terms(snapshot, start_date, end_date, unit_price, room_count, adult_count, child_count, guest_names):
    if snapshot:
        start_at, end_at, unit_price, total_amount = snapshot_terms(snapshot)
        start_date, end_date = date.fromisoformat(snapshot['checkin_date']), date.fromisoformat(snapshot['checkout_date'])
        room_count, adult_count, child_count = (snapshot[key] for key in ('room_count', 'adult_count', 'child_count'))
        guest_names = snapshot['guest_names']
    else:
        start_at, end_at = to_utc_datetime(start_date), to_utc_datetime(end_date)
    if end_date <= start_date:
        raise ValueError('酒店退房日期必须晚于入住日期。')
    if (any(not isinstance(count, int) or isinstance(count, bool) for count in (room_count, adult_count, child_count))
            or room_count < 1 or adult_count < 0 or child_count < 0 or adult_count + child_count < 1):
        raise ValueError('酒店房间数或入住人数无效。')
    nights = (end_date - start_date).days
    stay_amount = unit_price * nights
    price_basis = snapshot.get('price_basis') if snapshot else None
    if price_basis == 'per_room_stay':
        stay_amount = snapshot_amount(snapshot, 'room_stay_amount')
        if (stay_amount / nights).quantize(CENT) != unit_price:
            raise ValueError('酒店每晚报价金额与每间全程报价不一致。')
    elif price_basis not in (None, 'per_room_night'):
        raise ValueError('酒店报价金额的计价单位无效。')
    expected_total = stay_amount * room_count
    if snapshot:
        if expected_total != total_amount:
            raise ValueError('酒店报价金额与房间和晚数不一致。')
    else:
        total_amount = expected_total
    return start_at, end_at, unit_price, total_amount, start_date, end_date, room_count, adult_count, child_count, guest_names


def create_hotel_order(hotel_id: int, passenger_id: str, checkin_date=None, checkout_date=None,
                       idempotency_key: str | None = None, *, room_count=DEFAULT_ROOM_COUNT,
                       adult_count=DEFAULT_ADULT_COUNT, child_count=DEFAULT_CHILD_COUNT,
                       guest_names=None, booking_snapshot=None) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            identifiers = build_order_identifiers('hotel', user['id'], [hotel_id], idempotency_key)
            fields = hotel_request_fields(checkin_date, checkout_date, room_count, adult_count, child_count, guest_names)
            requested_terms = with_hotel_snapshot_fields(fields, booking_snapshot) if isinstance(booking_snapshot, dict) else fields
            request = creation_request_digest(hotel_id, **requested_terms, booking_snapshot=booking_snapshot)
            replay = find_creation_replay(cursor, user['id'], identifiers, idempotency_key, request)
            if replay is not None:
                return order_created_message(replay, '酒店')
            product = get_product(cursor, 'hotel', hotel_id, require_price=booking_snapshot is None)
            snapshot = resolve_snapshot(booking_snapshot, user_id=user['id'], product_type='hotel',
                                        product_id=product['id'], attributes=product['attributes'])
            cursor.execute('SELECT checkin_date, checkout_date, room_type FROM hotel_products WHERE product_id = %s', (product['id'],))
            hotel = cursor.fetchone()
            if hotel is None:
                raise ValueError(f'未找到酒店 {hotel_id}。')
            hotel_name, room_type = product['name'], hotel[2]
            if snapshot:
                if requested_terms != with_hotel_snapshot_fields(dict.fromkeys(fields), snapshot):
                    raise ValueError('入住信息与已审批报价不一致。')
                hotel_name = snapshot.get('hotel_name', hotel_name)[:200]
                room_type = snapshot.get('room_type', room_type)[:100]
            start_date, end_date = (None, None) if snapshot else resolve_service_dates(checkin_date, checkout_date, hotel[0], hotel[1])
            start_at, end_at, unit_price, total_amount, start_date, end_date, room_count, adult_count, child_count, guest_names = (
                hotel_terms(snapshot, start_date, end_date, product['unit_price'], room_count, adult_count, child_count,
                            [user['username']] if guest_names is None else guest_names)
            )
            guest_names = booking_names(guest_names)
            order = create_common_order(cursor, user_id=user['id'], product=product, order_type='hotel',
                total_amount=total_amount, service_start_at=start_at, service_end_at=end_at,
                identifiers=identifiers, creation_request=request, snapshot=snapshot,
                request_details=(room_count, adult_count, child_count, guest_names))
            if order['created']:
                if product['attributes'].get('source') not in ('meituan', 'rolling'):
                    ensure_available(cursor, 'hotel', product['id'], start_date, end_date, order['id'])
                cursor.execute('''INSERT INTO hotel_orders (order_id, hotel_product_id, hotel_name, room_type,
                    checkin_date, checkout_date, room_count, adult_count, child_count, guest_names, unit_price, total_amount)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)''',
                    (order['id'], product['id'], hotel_name, room_type, start_date, end_date,
                     room_count, adult_count, child_count, Jsonb(guest_names), unit_price, total_amount))
    return order_created_message(order, '酒店')


def create_car_order(rental_id: int, passenger_id: str, start_date=None, end_date=None,
                     idempotency_key: str | None = None) -> str:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            identifiers = build_order_identifiers('car', user['id'], [rental_id], idempotency_key)
            request = creation_request_digest(rental_id, start_date=request_date(start_date), end_date=request_date(end_date))
            replay = find_creation_replay(cursor, user['id'], identifiers, idempotency_key, request)
            if replay is not None:
                return order_created_message(replay, '租车')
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
                identifiers=identifiers, creation_request=request)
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
            transport = order['order_type']
            if transport in TRANSPORT_LABELS:
                cursor.execute(f'SELECT ticket_status FROM {transport}_orders WHERE order_id = %s', (order_id,))
                ticket = cursor.fetchone()
                if ticket and ticket[0] == 'issued':
                    raise ValueError('已出票订单需通过实际出票渠道办理退票。')
                cursor.execute(f"UPDATE {transport}_orders SET ticket_status = 'cancelled' WHERE order_id = %s", (order_id,))
            cursor.execute('''UPDATE orders SET status = 4, cancelled_time = CURRENT_TIMESTAMP,
                              updated_time = CURRENT_TIMESTAMP WHERE id = %s''', (order_id,))
    return f"订单 {order['order_no']} 已成功取消。"


def update_hotel_order(order_id: int, passenger_id: str, checkin_date, checkout_date, *,
                       room_count=None, adult_count=None, child_count=None, guest_names=None,
                       booking_snapshot=None) -> str:
    start_date, end_date = None, None
    if booking_snapshot is None:
        start_date, end_date = normalize_date(checkin_date, date.today()), normalize_date(checkout_date, date.today())
        if end_date <= start_date:
            raise ValueError('酒店退房日期必须晚于入住日期。')
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            require_confirmed_order(order, 'hotel')
            cursor.execute('''SELECT hotel_product_id, unit_price, room_count, adult_count, child_count, guest_names,
                                     hotel_name, room_type
                              FROM hotel_orders WHERE order_id = %s''', (order_id,))
            detail = cursor.fetchone()
            if detail is None:
                raise ValueError('酒店订单明细不存在。')
            product_id, unit_price, old_rooms, old_adults, old_children, old_guests, hotel_name, room_type = detail
            cursor.execute('SELECT attributes FROM products WHERE id = %s FOR UPDATE', (product_id,))
            attributes = cursor.fetchone()[0]
            snapshot = resolve_snapshot(booking_snapshot, user_id=user['id'], product_type='hotel',
                                        product_id=product_id, attributes=attributes)
            if snapshot:
                fields = hotel_request_fields(checkin_date, checkout_date, room_count, adult_count, child_count, guest_names)
                if with_hotel_snapshot_fields(fields, snapshot) != with_hotel_snapshot_fields(dict.fromkeys(fields), snapshot):
                    raise ValueError('入住信息与已审批报价不一致。')
                hotel_name = snapshot.get('hotel_name', hotel_name)[:200]
                room_type = snapshot.get('room_type', room_type)[:100]
            start_at, end_at, unit_price, total_amount, start_date, end_date, room_count, adult_count, child_count, names = (
                hotel_terms(snapshot, start_date, end_date, unit_price,
                            old_rooms if room_count is None else room_count,
                            old_adults if adult_count is None else adult_count,
                            old_children if child_count is None else child_count,
                            old_guests if guest_names is None else guest_names)
            )
            if snapshot or guest_names is not None:
                names = booking_names(names)
            if attributes.get('source') not in ('meituan', 'rolling'):
                ensure_available(cursor, 'hotel', product_id, start_date, end_date, order_id)
            cursor.execute('''UPDATE hotel_orders SET checkin_date = %s, checkout_date = %s,
                              room_count = %s, adult_count = %s, child_count = %s, guest_names = %s,
                              hotel_name = %s, room_type = %s, unit_price = %s, total_amount = %s WHERE order_id = %s''',
                           (start_date, end_date, room_count, adult_count, child_count, Jsonb(names),
                            hotel_name, room_type, unit_price, total_amount, order_id))
            update_order_dates(cursor, order_id, start_at, end_at, total_amount, snapshot)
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


def update_order_dates(cursor, order_id, start_at, end_at, total_amount, snapshot=None):
    cursor.execute('''UPDATE orders SET service_start_at = %s, service_end_at = %s, total_amount = %s,
                      booking_snapshot = %s, updated_time = CURRENT_TIMESTAMP WHERE id = %s''',
                   (start_at, end_at, total_amount, Jsonb(snapshot) if snapshot else None, order_id))


def update_transport_order(transport, order_id, passenger_id, product_id, passengers, booking_snapshot):
    label = TRANSPORT_LABELS[transport]
    with get_connection() as conn:
        with conn.cursor() as cursor:
            user = get_user_by_passenger_id(cursor, passenger_id)
            order = get_order_for_update(cursor, order_id, user['id'])
            require_confirmed_order(order, transport)
            cursor.execute(f'SELECT ticket_status, passengers FROM {transport}_orders WHERE order_id = %s', (order_id,))
            detail = cursor.fetchone()
            if detail is None:
                raise ValueError(f'{label}订单明细不存在。')
            if detail[0] == 'issued':
                raise ValueError('已出票订单需通过实际出票渠道办理改签。')
            product = get_product(cursor, transport, product_id, require_price=booking_snapshot is None)
            snapshot = resolve_snapshot(booking_snapshot, user_id=user['id'], product_type=transport,
                                        product_id=product['id'], attributes=product['attributes'])
            number, departure, arrival, start_at, end_at, class_name, train_type, names, unit_price, total_amount = (
                transport_terms(cursor, transport, product, snapshot, passengers, detail[1])
            )
            if transport == 'flight':
                cursor.execute('''UPDATE flight_orders SET flight_product_id = %s, flight_no = %s,
                                  departure_airport = %s, arrival_airport = %s, departure_at = %s,
                                  arrival_at = %s, passenger_name = %s, passengers = %s, cabin_class = %s,
                                  unit_price = %s, ticket_status = 'pending', seat_no = NULL WHERE order_id = %s''',
                               (product_id, number, departure, arrival, start_at, end_at, names[0], Jsonb(names),
                                class_name, unit_price, order_id))
            else:
                cursor.execute('''UPDATE train_orders SET train_product_id = %s, train_no = %s, train_type = %s,
                                  departure_station = %s, arrival_station = %s, departure_at = %s, arrival_at = %s,
                                  passengers = %s, seat_type = %s, unit_price = %s, total_amount = %s,
                                  ticket_status = 'pending' WHERE order_id = %s''',
                               (product_id, number, train_type, departure, arrival, start_at, end_at, Jsonb(names),
                                class_name, unit_price, total_amount, order_id))
            update_order_dates(cursor, order_id, start_at, end_at, total_amount, snapshot)
    return f"{label}订单 {order['order_no']} 已成功修改，尚未出票。"


def update_flight_order(order_id: int, passenger_id: str, new_flight_id: int, *,
                        passengers=None, booking_snapshot=None) -> str:
    return update_transport_order('flight', order_id, passenger_id, new_flight_id, passengers, booking_snapshot)


def update_train_order(order_id: int, passenger_id: str, new_train_id: int, *,
                       passengers=None, booking_snapshot=None) -> str:
    return update_transport_order('train', order_id, passenger_id, new_train_id, passengers, booking_snapshot)


def serialize_order(row):
    return {key: serialize_value(value) for key, value in row.items() if key != 'creation_request'}


def list_user_orders(user_id: int) -> List[Dict[str, Any]]:
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT * FROM orders WHERE user_id = %s ORDER BY created_time DESC, id DESC', (user_id,))
            rows = cursor.fetchall()
    return [serialize_order(row) for row in rows]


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
        if order_type not in ORDER_TYPES:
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
    return {'items': [serialize_order(row) for row in rows],
            'total': total, 'page': page, 'page_size': page_size}


def get_order_detail(user_id: int, order_id: int) -> Dict[str, Any]:
    with get_connection(rows_as_dict=True) as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT * FROM orders WHERE id = %s AND user_id = %s', (order_id, user_id))
            order = cursor.fetchone()
            if order is None:
                raise ValueError('订单不存在或不属于当前用户。')
            if order['order_type'] not in ORDER_TYPES:
                raise ValueError('不支持的订单类型。')
            cursor.execute(f"SELECT * FROM {order['order_type']}_orders WHERE order_id = %s", (order_id,))
            detail = cursor.fetchone()
    result = serialize_order(order)
    result['detail'] = {key: serialize_value(value) for key, value in detail.items()} if detail else None
    return result
