"""仅将用户选中的外部产品匹配到本地目录。"""

import hashlib
import json
from decimal import Decimal

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


def candidate_identity(candidate):
    details, kind = candidate['details'], candidate['product_type']
    if candidate.get('source') == 'rolling':
        return json.dumps(['rolling', kind, details['rolling_hotel_id'], details['rolling_rate_plan_id']])
    if kind == 'flight':
        fields = ('flight_no', 'departure_airport', 'arrival_airport', 'scheduled_departure')
    elif kind == 'train':
        fields = ('train_no', 'departure_station', 'arrival_station', 'scheduled_departure', 'seat_type')
    else:
        fields = ('hotel_name', 'location', 'room_type', 'rate_plan')
    return json.dumps([kind, *[details.get(field, '') for field in fields]], ensure_ascii=False)


def materialize_product(candidate):
    from datetime import date
    kind, details = candidate['product_type'], candidate['details']
    if kind not in ('flight', 'train', 'hotel') or not candidate.get('bookable'):
        raise ValueError('当前结果尚不能匹配为可下单产品。')
    identity = candidate_identity(candidate)
    source = candidate.get('source', 'meituan')
    code = ('RG-' if source == 'rolling' else 'MT-') + kind.upper() + '-' + hashlib.sha256(identity.encode()).hexdigest()[:40].upper()
    price = Decimal(candidate['price'])
    if kind == 'hotel' and candidate['price_basis'] == 'per_room_stay':
        nights = (date.fromisoformat(details['checkout_date']) - date.fromisoformat(details['checkin_date'])).days
        price = (price / nights).quantize(Decimal('0.01'))
    with get_connection() as conn:
        with conn.cursor() as cursor:
            # 相同来源产品串行匹配，避免并发选择留下孤立的公共产品。
            cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (identity,))
            if kind == 'flight':
                cursor.execute('''SELECT product_id, departure_airport, arrival_airport
                    FROM flight_products WHERE flight_no=%s AND scheduled_departure=%s''',
                    (details['flight_no'], details['scheduled_departure']))
                existing = cursor.fetchone()
                if existing:
                    if tuple(existing[1:]) != (details['departure_airport'], details['arrival_airport']):
                        raise ValueError('现有航班产品与查询路线不一致，请核对。')
                    cursor.execute('SELECT active FROM products WHERE id=%s', (existing[0],))
                    if not cursor.fetchone()[0]:
                        raise ValueError('所选本地航班产品已停用。')
                    return existing[0]
            cursor.execute('SELECT id,active FROM products WHERE product_code=%s', (code,))
            existing = cursor.fetchone()
            if existing:
                if not existing[1]:
                    raise ValueError('所选本地产品已停用。')
                return existing[0]
            attributes = {'source': source, 'external_key': identity, 'source_url': candidate['source_url']}
            cursor.execute('''INSERT INTO products (product_code,product_type,name,price,attributes)
                VALUES (%s,%s,%s,%s,%s) RETURNING id''',
                (code, kind, (details.get('hotel_name') or candidate['title'])[:200], price, Jsonb(attributes)))
            product_id = cursor.fetchone()[0]
            if kind == 'flight':
                cursor.execute('''INSERT INTO flight_products
                    (product_id,flight_no,departure_airport,arrival_airport,scheduled_departure,scheduled_arrival)
                    VALUES (%s,%s,%s,%s,%s,%s)''', (product_id, *[details[key] for key in
                    ('flight_no', 'departure_airport', 'arrival_airport', 'scheduled_departure', 'scheduled_arrival')]))
            elif kind == 'train':
                cursor.execute('''INSERT INTO train_products
                    (product_id,train_no,train_type,departure_station,arrival_station,scheduled_departure,scheduled_arrival,seat_type)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''', (product_id, *[details[key] for key in
                    ('train_no', 'train_type', 'departure_station', 'arrival_station', 'scheduled_departure', 'scheduled_arrival', 'seat_type')]))
            else:
                cursor.execute('''INSERT INTO hotel_products (product_id,location,room_type)
                    VALUES (%s,%s,%s)''', (product_id, details['location'], details['room_type'][:100]))
            return product_id
