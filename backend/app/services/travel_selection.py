"""卡片和聊天共用的用户隔离候选集、预订草稿与报价核对。"""

import copy
import re
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal

from backend.app.integrations.meituan import CHINA_TIME, MeituanTravelClient, normalize_results
from backend.app.services.travel_products import materialize_product
from backend.app.services.travel_quotes import seal_booking_snapshot


DETAIL_FIELDS = {'passengers', 'passenger_phones', 'guest_names', 'room_count', 'adult_count', 'child_count', 'child_ages',
                 'checkin_date', 'checkout_date', 'departure_date', 'seat_type', 'cabin_class', 'special_requests'}


def search_travel(product_type, query, user_id, session_id):
    query = {key: value.isoformat() if isinstance(value, (date, datetime)) else value
             for key, value in query.items() if value is not None}
    for field in ('departure_date', 'checkin_date', 'checkout_date'):
        if query.get(field) and date.fromisoformat(query[field]) < datetime.now(CHINA_TIME).date():
            raise ValueError('出行日期不能早于今天，请确认具体日期。')
    if query.get('checkin_date') and query.get('checkout_date') and query['checkout_date'] <= query['checkin_date']:
        raise ValueError('退房日期必须晚于入住日期。')
    if product_type == 'hotel':
        from backend.app.integrations.rolling import search_rolling_hotels
        result = search_rolling_hotels(query)
        result.update(user_id=int(user_id), session_id=session_id)
        return result
    if product_type in ('flight', 'train'):
        text = f"{query.get('departure_date', '')} {query.get('departure', '')}到{query.get('arrival', '')}"
        if product_type == 'flight':
            text += f"的直飞航班，{query.get('passenger_count', 1)}名成人{query.get('cabin_class', '经济舱')}，查询每人含税票价。"
        else:
            text += f"的火车高铁，{query.get('passenger_count', 1)}名成人{query.get('seat_type', '二等座')}票。"
    if query.get('query'):
        text += ' 需求：' + str(query['query'])[:1500]
    city = query.get('location') or query.get('city') or query.get('arrival') or query.get('departure') or '北京'
    raw = MeituanTravelClient().query(text, city=city)
    result = normalize_results(raw, product_type, query)
    result.update(user_id=int(user_id), session_id=session_id)
    return result


def public_result(result):
    return {key: value for key, value in result.items() if key not in ('user_id', 'session_id')}


def public_draft(draft):
    return {key: value for key, value in draft.items()
            if not key.startswith('_') and key not in ('booking_snapshot', 'user_id', 'session_id')}


class TravelSelectionService:
    def __init__(self, user_id, session_id, searches, drafts):
        if not user_id or not session_id:
            raise ValueError('缺少当前登录用户或会话。')
        self.user_id, self.session_id = int(user_id), session_id
        self.searches, self.drafts = copy.deepcopy(searches or {}), copy.deepcopy(drafts or {})

    def result(self, search_id):
        result = self.searches.get(search_id)
        if not result or result.get('user_id') != self.user_id or result.get('session_id') != self.session_id:
            raise ValueError('查询结果不属于当前用户或会话，请重新查询。')
        if datetime.fromisoformat(result['expires_at']) <= datetime.now(timezone.utc):
            raise ValueError('候选报价已过期，请重新查询后选择。')
        return result

    def candidate(self, search_id, candidate_id):
        result = self.result(search_id)
        candidate = next((item for item in result['candidates'] if item['candidate_id'] == candidate_id), None)
        if candidate is None:
            raise ValueError('所选候选项不存在，请重新选择。')
        return result, candidate

    def select(self, search_id, candidate_id):
        result, candidate = self.candidate(search_id, candidate_id)
        if candidate['product_type'] == 'hotel' and not candidate['details'].get('room_type'):
            raise ValueError('请先查看酒店房型，再选择具体房型套餐。')
        details = {**candidate['details'], 'passengers': [], 'guest_names': [], 'room_count': result['query'].get('room_count', 1),
                   'adult_count': result['query'].get('adult_count', 1), 'child_count': result['query'].get('child_count', 0)}
        draft = {'draft_id': uuid.uuid4().hex, 'revision': 1, 'user_id': self.user_id,
                 'session_id': self.session_id, 'search_id': search_id, 'candidate_id': candidate_id,
                 'product_type': candidate['product_type'], 'title': candidate['title'], 'details': details}
        return self.rebuild(draft, result, candidate)

    def draft(self, draft_id, revision=None):
        if type(revision) is not int:
            raise ValueError('请提供预订草稿的最新版本号。')
        draft = self.drafts.get(draft_id)
        if not draft or draft.get('user_id') != self.user_id or draft.get('session_id') != self.session_id:
            raise ValueError('预订草稿不存在或不属于当前会话。')
        if revision is not None and draft['revision'] != revision:
            raise ValueError('预订内容已更新，请刷新后核对最新版本。')
        return copy.deepcopy(draft)

    def update(self, draft_id, revision, changes):
        draft = self.draft(draft_id, revision)
        self.check_changes(changes)
        result, candidate = self.candidate(draft['search_id'], draft['candidate_id'])
        before = draft['details']
        details = {**before, **changes}
        if details.get('passenger_phones') and len(details['passenger_phones']) != len(details.get('passengers', [])):
            raise ValueError('请为每位乘车人填写对应的联系方式。')
        price_fields = ('checkin_date', 'checkout_date', 'room_count', 'adult_count', 'child_count', 'child_ages', 'departure_date', 'seat_type', 'cabin_class')
        needs_refresh = any(key in changes and changes[key] != before.get(key) for key in price_fields)
        needs_refresh |= len(details.get('passengers', [])) != result['query'].get('passenger_count', 1) if details.get('passengers') else False
        draft.update(details=details, revision=draft['revision'] + 1)
        if needs_refresh:
            query = {**result['query'], **{key: details[key] for key in price_fields if key in details},
                     'passenger_count': len(details.get('passengers', [])) or 1}
            if draft['product_type'] == 'hotel':
                if len(self.matching_offers(candidate, result)) > 1:
                    raise ValueError('原查询有多个同名房型套餐，请重新查询并选择具体套餐。')
                query.update(hotel_name=candidate['details']['hotel_name'], room_type=candidate['details']['room_type'])
                if candidate.get('source') == 'rolling':
                    query['rolling_hotel_id'] = candidate['details']['rolling_hotel_id']
            refreshed = search_travel(draft['product_type'], query, self.user_id, self.session_id)
            matches = self.matching_offers(candidate, refreshed)
            if len(matches) != 1:
                raise ValueError('新条件下无法唯一确认原班次或房型套餐，请重新查询并选择。')
            result, candidate = refreshed, matches[0]
            self.searches[result['search_id']] = result
            draft.update(search_id=result['search_id'], candidate_id=candidate['candidate_id'], title=candidate['title'])
            draft['details'] = {**details, **candidate['details'], **{key: details[key] for key in
                ('passengers', 'passenger_phones', 'guest_names', 'room_count', 'adult_count', 'child_count', 'special_requests') if key in details}}
        return self.rebuild(draft, result, candidate)

    @staticmethod
    def check_changes(changes):
        if isinstance(changes, dict) and ('room_type' in changes or 'rate_plan' in changes):
            raise ValueError('更换房型或套餐需要重新查询酒店并选择新的房型套餐，不能沿用当前报价。')
        if not isinstance(changes, dict) or set(changes) - DETAIL_FIELDS:
            raise ValueError('只能补充预订信息，不能提交或修改产品价格。')
        for key, value in changes.items():
            if key in ('passengers', 'guest_names'):
                if not isinstance(value, list) or not value or len(value) > 99 or any(not isinstance(name, str) or not name.strip() or len(name) > 100 for name in value):
                    raise ValueError('请提供有效的姓名列表。')
            elif key == 'passenger_phones':
                if (not isinstance(value, list) or not value or len(value) > 99
                        or any(not isinstance(phone, str) or not re.fullmatch(r'\+?[0-9][0-9 ()-]{5,23}[0-9]', phone)
                               or not 7 <= len(re.sub(r'\D', '', phone)) <= 15 for phone in value)):
                    raise ValueError('请为每位乘车人填写有效的联系电话。')
            elif key == 'child_ages':
                if not isinstance(value, list) or len(value) > 99 or any(type(age) is not int or not 0 <= age <= 17 for age in value):
                    raise ValueError('请提供每间房儿童年龄列表，每个年龄为 0～17 的整数。')
            elif key in ('room_count', 'adult_count', 'child_count'):
                if type(value) is not int or value < (0 if key == 'child_count' else 1) or value > 99:
                    raise ValueError('房间数和人数必须在有效范围内。')
            elif key.endswith('_date'):
                if not isinstance(value, str):
                    raise ValueError('日期须为 YYYY-MM-DD。')
                date.fromisoformat(value)
            elif not isinstance(value, str) or len(value) > 1000:
                raise ValueError('预订补充信息格式不正确。')

    @staticmethod
    def same_offer(first, second):
        if first['product_type'] != second['product_type']:
            return False
        if first.get('source') == 'rolling' or second.get('source') == 'rolling':
            return first.get('source') == second.get('source') and all(
                first['details'].get(key) == second['details'].get(key)
                for key in ('rolling_hotel_id', 'rolling_rate_plan_id'))
        kind = first['product_type']
        keys = {'flight': ('flight_no', 'departure_airport', 'arrival_airport'),
                'train': ('train_no', 'departure_station', 'arrival_station'),
                'hotel': ('hotel_name', 'location', 'room_type', 'rate_plan')}[kind]
        return all(first['details'].get(key) == second['details'].get(key) for key in keys)

    @classmethod
    def matching_offers(cls, expected, result):
        return [item for item in result['candidates'] if cls.same_offer(expected, item)]

    def rebuild(self, draft, result, candidate):
        details, kind = draft['details'], draft['product_type']
        missing = list(candidate['blocking_reasons'])
        if kind in ('flight', 'train') and not details.get('passengers'):
            missing.append('乘客姓名')
        if kind == 'train' and not details.get('passenger_phones'):
            missing.append('乘车人联系方式')
        if kind == 'hotel':
            if not details.get('guest_names'):
                missing.append('入住人姓名')
            if not details.get('checkin_date') or not details.get('checkout_date'):
                missing.append('入住和退房日期')
        product_id = materialize_product(candidate) if candidate['bookable'] else None
        snapshot, total = None, None
        if not missing:
            price = Decimal(candidate['price'])
            snapshot = {'source': result['source'], 'is_simulated': True, 'user_id': self.user_id,
                        'draft_id': draft['draft_id'], 'draft_revision': draft['revision'],
                        'session_id': self.session_id, 'product_type': kind, 'product_id': product_id,
                        'search_id': result['search_id'], 'candidate_id': candidate['candidate_id'],
                        'source_url': candidate['source_url'], 'raw_price': candidate['raw_price'],
                        'quote_notice': candidate.get('quote_notice', ''),
                        'price_basis': candidate['price_basis'], 'queried_at': result['queried_at'],
                        'expires_at': result['expires_at'], 'title': draft['title'], **details}
            if kind == 'hotel':
                if len(self.matching_offers(candidate, result)) > 1:
                    snapshot['hotel_offer_ambiguous'] = True
                start, end = date.fromisoformat(details['checkin_date']), date.fromisoformat(details['checkout_date'])
                if end <= start:
                    raise ValueError('退房日期必须晚于入住日期。')
                nights = (end - start).days
                per_room_stay = price if candidate['price_basis'] == 'per_room_stay' else price * nights
                total = per_room_stay * details['room_count']
                unit = (per_room_stay / nights).quantize(Decimal('0.01'))
                snapshot.update(room_stay_amount=format(per_room_stay, '.2f'),
                                service_start_at=datetime.combine(start, time.min, tzinfo=timezone.utc).isoformat(),
                                service_end_at=datetime.combine(end, time.min, tzinfo=timezone.utc).isoformat())
            else:
                unit, total = price, price * len(details['passengers'])
                snapshot.update(service_start_at=details['scheduled_departure'], service_end_at=details['scheduled_arrival'])
            snapshot.update(unit_price=format(unit, '.2f'), total_amount=format(total, '.2f'))
            snapshot = seal_booking_snapshot(snapshot)
        draft.update(source=result['source'], quote_notice=candidate.get('quote_notice', ''),
                     product_id=product_id, missing_fields=missing, ready=not missing,
                     total_amount=format(total, '.2f') if total is not None else None,
                     booking_snapshot=snapshot, source_url=candidate['source_url'], expires_at=result['expires_at'])
        self.drafts[draft['draft_id']] = draft
        return draft

    def submit(self, draft_id, revision):
        draft = self.draft(draft_id, revision)
        self.result(draft['search_id'])
        if draft['product_type'] == 'train' and not draft['details'].get('passenger_phones'):
            raise ValueError('请为每位乘车人补充联系方式并保存后再提交审批。')
        if not draft['ready'] or not draft.get('booking_snapshot'):
            raise ValueError('预订信息或明确报价尚未补齐，不能提交审批。')
        return draft


def booking_tool_call(draft):
    kind, details = draft['product_type'], draft['details']
    args = {kind + '_id': draft['product_id'], 'draft_id': draft['draft_id'], 'draft_revision': draft['revision']}
    if kind == 'hotel':
        args.update({key: details[key] for key in ('checkin_date', 'checkout_date', 'room_count', 'adult_count', 'child_count', 'guest_names')})
    else:
        args['passengers'] = details['passengers']
    return {'id': 'booking-' + uuid.uuid4().hex, 'name': 'book_' + kind, 'args': args}
