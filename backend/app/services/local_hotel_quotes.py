"""从本地目录查询有明确单价的酒店，供模拟预订使用。"""

from datetime import date, datetime
from decimal import Decimal

from backend.app.db.database import get_connection
from backend.app.integrations.meituan import CHINA_TIME


def search_local_hotel_quotes(*, location, checkin_date, checkout_date, room_count=1,
                             adult_count=1, child_count=0, limit=5, hotel_name=None,
                             room_type=None, max_price=None):
    if not checkin_date or not checkout_date:
        raise ValueError('请同时提供入住和退房日期。')
    start, end = date.fromisoformat(checkin_date), date.fromisoformat(checkout_date)
    if start < datetime.now(CHINA_TIME).date() or end <= start:
        raise ValueError('入住日期不能早于今天，退房日期必须晚于入住日期。')
    for value, minimum, maximum in ((room_count, 1, 99), (adult_count, 1, 99),
                                    (child_count, 0, 99), (limit, 1, 20)):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError('请提供有效的房间数、人数和查询数量。')
    if max_price is not None and (not Decimal(str(max_price)).is_finite() or max_price <= 0):
        raise ValueError('每间每晚预算必须是有效正数。')
    conditions = ["p.product_type='hotel'", 'p.active', 'p.price>0',
                  "COALESCE(p.attributes->>'source', '') NOT IN ('meituan', 'rolling')",
                  'COALESCE(h.max_guests, 2)*%s>=%s',
                  '''NOT EXISTS (SELECT 1 FROM hotel_orders detail JOIN orders o ON o.id=detail.order_id
                      WHERE detail.hotel_product_id=p.id AND o.status IN (1,2,3)
                        AND detail.checkin_date<%s AND detail.checkout_date>%s)''']
    params = [room_count, adult_count + child_count, end, start]
    if location:
        # 与既有地点筛选保持一致，不能为补足结果数量放宽行政区。
        from backend.app.core.utils import normalize_location_keyword
        requested_location = location.strip().replace('市', '')
        conditions.append("replace(h.location, '市', '') ILIKE %s")
        params.append('%' + normalize_location_keyword(requested_location) + '%')
        if requested_location.startswith('深圳'):
            conditions.append('h.location ILIKE %s')
            params.append('%深圳%')
    for value, column in ((hotel_name, 'p.name'), (room_type, 'h.room_type')):
        if value:
            conditions.append(column + ' ILIKE %s')
            params.append('%' + value + '%')
    if max_price is not None:
        conditions.append('p.price<=%s')
        params.append(Decimal(str(max_price)))
    with get_connection(rows_as_dict=True) as conn:
        rows = conn.execute('''SELECT p.id,p.name,p.price,h.location,h.room_type
            FROM products p JOIN hotel_products h ON h.product_id=p.id WHERE ''' +
            ' AND '.join(conditions) + ' ORDER BY p.price,p.id LIMIT %s', (*params, limit)).fetchall()
    nights = (end - start).days
    return [{**row, 'source': 'local_catalog', 'is_simulated': True,
             'price': format(row['price'], '.2f'), 'price_basis': 'per_room_night',
             'total_amount': format(row['price'] * nights * room_count, '.2f'),
             'checkin_date': start.isoformat(), 'checkout_date': end.isoformat(), 'nights': nights,
             'room_count': room_count, 'adult_count': adult_count, 'child_count': child_count,
             'booked': False, 'quote_notice': '本地目录模拟报价，非美团实时价格；仅创建本地模拟订单。'}
            for row in rows]
