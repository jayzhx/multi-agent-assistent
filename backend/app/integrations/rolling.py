"""通过 Rolling MCP 查询酒店，并按房型均价生成本地模拟报价。"""

import asyncio
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx

from backend.app.admin.connections import mcp_rpc
from backend.app.core.settings import get_settings
from backend.app.integrations.meituan import money_value


SIMULATION_NOTICE = ('按 Rolling 房型平均价 × 入住晚数 × 房间数计算本地模拟金额；'
                     '均价可能取整，税费及供应商最终成交价未确认，不代表真实锁房或付款。')


class RollingHotelClient:
    def __init__(self, *, api_key=None):
        settings = get_settings()
        self.api_key = settings.ROLLING_API_KEY if api_key is None else api_key
        self.url = settings.ROLLING_MCP_URL

    def call(self, name, arguments):
        if name not in {'searchHotels', 'getHotelDetail'}:
            raise ValueError('Rolling 酒店集成仅允许搜索和房型查价。')
        if not self.api_key:
            raise ValueError('Rolling 酒店查询尚未配置，请在服务端设置 ROLLING_API_KEY。')
        connection = {'url': self.url, 'transport': 'streamable_http',
                      'auth_type': 'bearer', 'credential': self.api_key}
        try:
            result = asyncio.run(mcp_rpc(connection, 'tools/call', {'name': name, 'arguments': arguments}))
            payload = result.get('structuredContent')
            if not isinstance(payload, dict):
                payload = next((json.loads(item['text']) for item in result.get('content', [])
                                if item.get('type') == 'text'), None)
            if not isinstance(payload, dict) or payload.get('success') is not True:
                raise ValueError('查询未成功。')
            return payload
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            # 不向模型、浏览器或审计信息回显上游异常正文和鉴权凭据。
            raise ValueError('Rolling 酒店查询未完成，请检查服务端配置或调整条件后重试。') from None


def search_rolling_hotels(query):
    if not query.get('checkin_date') or not query.get('checkout_date'):
        raise ValueError('查询 Rolling 酒店需明确入住和退房日期，请补充后查询。')
    start, end = (date.fromisoformat(query[key]) for key in ('checkin_date', 'checkout_date'))
    nights = (end - start).days
    if not 1 <= nights <= 28:
        raise ValueError('Rolling 酒店每次查询需入住 1～28 晚。')
    rooms, adults, children = (query.get(key, default) for key, default in
                              (('room_count', 1), ('adult_count', 1), ('child_count', 0)))
    for value, minimum in ((rooms, 1), (adults, 1), (children, 0)):
        if type(value) is not int or not minimum <= value <= 99:
            raise ValueError('酒店房间数和每间入住人数必须在有效范围内。')
    ages = query.get('child_ages') or []
    if not isinstance(ages, list) or len(ages) != children or any(type(age) is not int or not 0 <= age <= 17 for age in ages):
        raise ValueError('请补充每间房每位儿童的年龄（0～17 岁），再重新查询酒店。')
    client = RollingHotelClient()
    if query.get('rolling_hotel_id') or query.get('hotel_name'):
        arguments = {'dateParam': {'checkInDate': start.isoformat(), 'checkOutDate': end.isoformat()},
                     'occupancyParam': {'roomCount': rooms, 'adultCount': adults,
                                        'childCount': children, 'childAgeDetails': ages}}
        if query.get('rolling_hotel_id'):
            arguments['hotelId'] = int(query['rolling_hotel_id'])
        else:
            arguments['name'] = query['hotel_name']
        payload = client.call('getHotelDetail', arguments)
    else:
        place = query.get('place') or query.get('location')
        if not place:
            raise ValueError('请明确酒店所在城市或地点后查询。')
        arguments = {'originQuery': query.get('query') or f'{place}，{start}入住、{end}退房，{rooms}间房、每间{adults}位成人',
                     'place': place, 'placeType': query.get('place_type') or
                     ('区/县' if any(word in str(place) for word in ('区', '县')) else '城市'),
                     'checkInParam': {'checkInDate': start.isoformat(), 'stayNights': nights, 'adultCount': adults},
                     'size': min(max(int(query.get('limit', 5)), 1), 10)}
        if query.get('max_price') is not None:
            arguments['hotelTags'] = {'maxPricePerNight': query['max_price']}
        payload = client.call('searchHotels', arguments)
    return normalize_rolling_results(payload, query)


def normalize_rolling_results(payload, query, *, now=None):
    now = now or datetime.now(timezone.utc)
    room_query = 'roomRatePlans' in payload
    rows = payload.get('roomRatePlans' if room_query else 'hotelInformationList') or []
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        hotel = payload if room_query else row
        price_data = row if room_query else (row.get('price') or {})
        raw_price = price_data.get('averagePrice' if room_query else 'lowestPrice')
        price = money_value(raw_price) if room_query or price_data.get('hasPrice') is True else None
        hotel_id = hotel.get('hotelId')
        rate_id = row.get('ratePlanId', '') if room_query else ''
        room_name = str(row.get('roomName') or '').strip() if room_query else ''
        hotel_name = str(hotel.get('name') or '').strip()
        reasons = []
        if not price:
            reasons.append('Rolling 未返回有效的数值报价。')
        if price_data.get('currency') != 'CNY':
            reasons.append('Rolling 报价币种不是人民币，不能直接计算本地订单。')
        if not hotel_id or not hotel_name:
            reasons.append('缺少 Rolling 酒店标识或名称。')
        if room_query:
            if not rate_id or not room_name:
                reasons.append('缺少明确的房型套餐标识。')
            if query.get('rolling_hotel_id') and hotel_id != query['rolling_hotel_id']:
                reasons.append('返回的 Rolling 酒店与所选酒店不一致。')
            if any(payload.get(source) != query.get(target) for source, target in
                   (('checkIn', 'checkin_date'), ('checkOut', 'checkout_date'))):
                reasons.append('Rolling 返回的入住或退房日期与查询条件不一致。')
            maximum = (row.get('roomInfo') or {}).get('maxOccupancy')
            if isinstance(maximum, int) and query.get('adult_count', 1) + query.get('child_count', 0) > maximum:
                reasons.append('每间入住人数超过房型允许人数。')
        else:
            reasons.append('请查看并选择具体房型套餐后创建本地预订草稿。')
        if not query.get('checkin_date') or not query.get('checkout_date'):
            reasons.append('请补充入住和退房日期。')
        notice = SIMULATION_NOTICE if room_query else '酒店搜索最低均价仅供比较，请选择具体房型后核对本地模拟总额。'
        if room_query and row.get('isOnRequest'):
            notice += ' 此套餐标记为需确认，创建本地订单不代表供应商确认有房。'
        details = {'hotel_name': hotel_name, 'location': query.get('location') or query.get('place') or hotel.get('address', ''),
                   'rolling_hotel_id': hotel_id, 'rolling_rate_plan_id': rate_id,
                   'room_type': room_name, 'rate_plan': row.get('ratePlanName') or room_name,
                   'checkin_date': query.get('checkin_date'), 'checkout_date': query.get('checkout_date'),
                   'adult_count': query.get('adult_count', 1), 'child_count': query.get('child_count', 0),
                   'child_ages': query.get('child_ages') or [], 'occupancy_basis': 'per_room',
                   'meal': row.get('mealTypeStr', ''), 'cancel_policy': row.get('cancelPolicy', ''),
                   'is_on_request': row.get('isOnRequest'),
                   'pricing_mode': 'average_price_simulation' if room_query else 'search_minimum'}
        candidates.append({'candidate_id': uuid.uuid4().hex, 'product_type': 'hotel', 'source': 'rolling',
            'title': room_name or hotel_name, 'source_url': str(hotel.get('bookingUrl') or ''),
            'price': price, 'raw_price': str(raw_price) if raw_price is not None else '',
            'price_basis': 'per_room_night', 'bookable': not reasons, 'blocking_reasons': reasons,
            'details': details, 'quote_notice': notice, 'evidence': json.dumps(row, ensure_ascii=False)})
    return {'search_id': uuid.uuid4().hex, 'source': 'rolling', 'product_type': 'hotel',
            'queried_at': now.isoformat(), 'expires_at': (now + timedelta(seconds=get_settings().ROLLING_QUOTE_TTL)).isoformat(),
            'raw_text': json.dumps(payload, ensure_ascii=False), 'query': query, 'candidates': candidates[:20]}
