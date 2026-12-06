"""结构化卡片操作与聊天工具共用草稿，提交后进入原有敏感节点。"""

import asyncio

from langchain_core.messages import AIMessage, HumanMessage
from pydantic import TypeAdapter, ValidationError

from backend.app.core.humanloop_manager import approvals_enabled
from backend.app.integrations.meituan import CHINA_TIME
from backend.app.services.travel_selection import (
    TravelSelectionService, booking_tool_call, public_draft, public_result, search_travel,
)

BOOKING_TYPES = {'book_flight': 'flight', 'book_train': 'train', 'book_hotel': 'hotel'}
PRODUCT_ID = TypeAdapter(int)


def state_service(state, config):
    request = config['configurable']
    return TravelSelectionService(request.get('user_id'), request.get('thread_id'),
                                  state.get('travel_searches', {}), state.get('booking_drafts', {}))


def collect_booking_snapshots(calls, state, config):
    snapshots = {}
    draft_ids = set()
    selected_products = {(draft.get('product_type'), draft['product_id'])
                         for draft in (state.get('booking_drafts') or {}).values() if draft.get('product_id') is not None}
    for call in calls:
        args = call.get('args', {})
        draft_id = args.get('draft_id')
        if not draft_id:
            kind = BOOKING_TYPES.get(call['name'])
            if kind and selected_products:
                try:
                    product_id = PRODUCT_ID.validate_python(args.get(kind + '_id'))
                except ValidationError:
                    continue
                if (kind, product_id) in selected_products:
                    raise ValueError('从外部查询选中的产品需要使用对应的预订草稿。')
            continue
        if not isinstance(draft_id, str):
            raise ValueError('预订草稿编号无效，请重新选择。')
        if draft_id in draft_ids:
            raise ValueError('同一预订草稿不能在一次审批中重复提交。')
        draft_ids.add(draft_id)
        service = state_service(state, config)
        if type(args.get('draft_revision')) is not int:
            raise ValueError('请使用预订草稿的最新版本号提交。')
        draft = service.submit(draft_id, args.get('draft_revision'))
        canonical = booking_tool_call(draft)['args']
        allowed_names = {'flight': {'book_flight', 'update_ticket_to_new_flight'},
                         'train': {'book_train', 'update_train'}, 'hotel': {'book_hotel', 'update_hotel'}}
        if call['name'] not in allowed_names[draft['product_type']]:
            raise ValueError('预订草稿与审批工具类型不匹配。')
        for key, value in canonical.items():
            if call['name'].startswith('update_') and key in ('flight_id', 'train_id'):
                key = 'new_' + key
            if key in args and args[key] != value:
                raise ValueError('提交参数与预订草稿不一致，请重新确认。')
        if call['name'] == 'update_hotel':
            from backend.app.services.order_service import get_order_detail
            order = get_order_detail(service.user_id, args.get('order_id'))
            assert_hotel_change_product(order, draft)
        snapshots[call['id']] = draft['booking_snapshot']
    return snapshots


def assert_unused_booking_drafts(snapshots, session_id):
    if not snapshots:
        return
    from backend.app.db.database import get_connection
    with get_connection() as conn:
        for snapshot in snapshots.values():
            used = conn.execute('''SELECT EXISTS (SELECT 1 FROM pending_actions action,
                LATERAL jsonb_each(COALESCE(action.action->'booking_snapshots','{}'::jsonb)) quote
                WHERE action.session_id=%s AND quote.value->>'draft_id'=%s)''',
                (session_id, snapshot['draft_id'])).fetchone()[0]
            if used:
                raise ValueError('此预订草稿已提交过审批。再次购买请重新选择产品建立新草稿。')


def assert_hotel_change_product(order, draft):
    if order['order_type'] != 'hotel' or draft['product_id'] != order['detail']['hotel_product_id']:
        raise ValueError('新报价必须对应原酒店房型套餐，请重新选择原订单对应的套餐。')


async def prepare_order_change(order, payload, state, config):
    """订单页与管理员变更先取得新报价，再复用同一草稿和审批快照。"""
    service = state_service(state, config)
    kind = order['order_type']
    if payload.draft_id:
        draft = service.submit(payload.draft_id, payload.draft_revision)
        if draft['product_type'] != kind:
            raise ValueError('新预订草稿与订单类型不一致。')
        if kind == 'hotel':
            assert_hotel_change_product(order, draft)
        return draft, service
    source = order.get('booking_snapshot') or {}
    if source.get('source') not in ('meituan', 'rolling'):
        # 新目标也可能来自美团，不能用产品参考价格替代它的新报价。
        product_id = payload.new_flight_id if kind == 'flight' else payload.new_train_id if kind == 'train' else None
        if product_id:
            from backend.app.db.database import get_connection
            with get_connection() as conn:
                row = conn.execute('SELECT attributes FROM products WHERE id=%s AND product_type=%s', (product_id, kind)).fetchone()
            if row and row[0].get('source') == 'meituan':
                source = {'source': 'meituan'}
        if source.get('source') not in ('meituan', 'rolling'):
            return None, service
    details = order['detail']
    if kind == 'hotel':
        if source.get('hotel_offer_ambiguous'):
            raise ValueError('原报价有多个同名房型套餐，请通过聊天重新查询并选择具体套餐后再申请修改。')
        query = {'hotel_name': source.get('hotel_name') or details['hotel_name'],
                 'location': source.get('location', ''), 'room_type': details['room_type'],
                 'checkin_date': payload.start_date.isoformat() if payload.start_date else details['checkin_date'],
                 'checkout_date': payload.end_date.isoformat() if payload.end_date else details['checkout_date'],
                 'room_count': payload.room_count if payload.room_count is not None else details['room_count'],
                 'adult_count': payload.adult_count if payload.adult_count is not None else details['adult_count'],
                 'child_count': payload.child_count if payload.child_count is not None else details['child_count']}
        changes = {key: query[key] for key in ('checkin_date', 'checkout_date', 'room_count', 'adult_count', 'child_count')}
        changes['guest_names'] = payload.guest_names if payload.guest_names is not None else details['guest_names']
        expected = {'details': {'hotel_name': query['hotel_name'], 'location': query['location'],
                               'room_type': query['room_type'], 'rate_plan': source.get('rate_plan', query['room_type'])}, 'product_type': kind}
        if source.get('source') == 'rolling':
            query.update(rolling_hotel_id=source['rolling_hotel_id'], child_ages=source.get('child_ages', []))
            expected.update(source='rolling')
            expected['details'].update({key: source[key] for key in ('rolling_hotel_id', 'rolling_rate_plan_id')})
    else:
        target_id = (payload.new_flight_id if kind == 'flight' else payload.new_train_id) or details[kind + '_product_id']
        from backend.app.db.database import get_connection
        with get_connection(rows_as_dict=True) as conn:
            target = conn.execute(f'SELECT * FROM {kind}_products WHERE product_id=%s', (target_id,)).fetchone()
        if not target:
            raise ValueError('目标班次不存在。')
        names = payload.passengers if payload.passengers is not None else details.get('passengers') or [details.get('passenger_name')]
        query = {'departure_date': target['scheduled_departure'].astimezone(CHINA_TIME).date().isoformat(),
                 'departure': target['departure_airport' if kind == 'flight' else 'departure_station'],
                 'arrival': target['arrival_airport' if kind == 'flight' else 'arrival_station'],
                 'passenger_count': len(names), 'query': '指定班次 ' + target['flight_no' if kind == 'flight' else 'train_no']}
        query['cabin_class' if kind == 'flight' else 'seat_type'] = source.get('cabin_class', '经济舱') if kind == 'flight' else target['seat_type']
        changes, expected = {'passengers': names}, {'product_type': kind, 'details': dict(target)}
    result = await asyncio.to_thread(search_travel, kind, query, service.user_id, service.session_id)
    service.searches[result['search_id']] = result
    matches = service.matching_offers(expected, result)
    if len(matches) != 1 or not matches[0]['bookable']:
        raise ValueError('修改条件下没有完整且一致的新报价，请通过聊天重新查询选择后再申请修改。')
    candidate = matches[0]
    draft = await asyncio.to_thread(service.select, result['search_id'], candidate['candidate_id'])
    draft = await asyncio.to_thread(service.update, draft['draft_id'], draft['revision'], changes)
    if kind == 'hotel':
        assert_hotel_change_product(order, draft)
    return service.submit(draft['draft_id'], draft['revision']), service


async def handle_booking_action(session_data, previous, config, action, emit):
    from backend.app.services.chat_service import multi_agentic_graph, save_graph_approval
    from backend.app.admin.runtime import check_tool_enabled
    service = state_service(previous.values, config)
    action = action.model_dump(exclude_none=True) if hasattr(action, 'model_dump') else action
    result_set, draft = None, None
    if action['type'] == 'select':
        result, candidate = service.candidate(action.get('search_id'), action.get('candidate_id'))
        if candidate['product_type'] == 'hotel' and not candidate['details'].get('room_type'):
            check_tool_enabled('search_hotel_rooms', 'agent-book_hotel')
            query = {**result['query'], 'hotel_name': candidate['details']['hotel_name']}
            if candidate.get('source') == 'rolling':
                query['rolling_hotel_id'] = candidate['details']['rolling_hotel_id']
            result_set = await asyncio.to_thread(search_travel, 'hotel', query, service.user_id, service.session_id)
            service.searches[result_set['search_id']] = result_set
            answer = '已查询所选酒店的房型，请选择具体房型套餐；报价不完整时需继续补充查询条件。'
        else:
            agent_id = 'agent-book_hotel' if candidate['product_type'] == 'hotel' else 'agent-update_flight'
            check_tool_enabled('prepare_travel_booking', agent_id)
            draft = await asyncio.to_thread(service.select, action.get('search_id'), action.get('candidate_id'))
            answer = '已选择产品，请补齐预订信息并核对报价，确认后再提交审批。'
    elif action['type'] == 'update_draft':
        draft = await asyncio.to_thread(service.update, action.get('draft_id'), action.get('revision'), action.get('details') or {})
        answer = '预订信息已更新。' + ('请核对总额，确认后提交审批。' if draft['ready'] else '还需补充：' + '、'.join(draft['missing_fields']))
    elif action['type'] == 'submit':
        if not approvals_enabled():
            raise ValueError('当前未启用审批，暂不能提交预订。')
        draft = service.submit(action.get('draft_id'), action.get('revision'))
        call = booking_tool_call(draft)
        agent_id = 'book_hotel' if draft['product_type'] == 'hotel' else 'update_flight'
        check_tool_enabled(call['name'], 'agent-' + agent_id)
        await asyncio.to_thread(multi_agentic_graph.update_state, config, {
            'messages': [HumanMessage(content='用户已核对预订草稿并明确提交审批。'), AIMessage(content='', tool_calls=[call])],
            'travel_searches': service.searches, 'booking_drafts': service.drafts}, as_node=agent_id)
        snapshot = await asyncio.to_thread(multi_agentic_graph.get_state, config)
        return await save_graph_approval(session_data, snapshot, emit)
    else:
        raise ValueError('不支持的预订操作。')
    await asyncio.to_thread(multi_agentic_graph.update_state, config, {
        'messages': [HumanMessage(content='用户选择或补充预订信息。'), AIMessage(content=answer)],
        'travel_searches': service.searches, 'booking_drafts': service.drafts}, as_node='primary_assistant')
    if emit:
        if result_set:
            await emit({'type': 'travel_results', 'result_set': public_result(result_set)})
        if draft:
            await emit({'type': 'booking_draft', 'draft': public_draft(draft)})
    return answer
