import asyncio
import unittest
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

with patch('qdrant_client.QdrantClient.get_collections', return_value=SimpleNamespace(collections=[])):
    from backend.app.services import chat_service
    from backend.app.agents.tools.flights import book_flight
    from backend.app.agents.tools.trains import book_train, search_trains
    from backend.app.api import main as web_main
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import tool_node
from backend.app.core.auth_manager import create_user
from backend.app.core.state import State
from backend.app.db.checkpoints import PostgresCheckpointer
from backend.app.db.database import get_connection
from backend.app.db.session_lock import session_lock
from backend.app.db.user_data_manager import (
    get_pending_action, get_user_session, sync_session_identity, update_user_chat_history,
)
from backend.app.integrations.meituan import normalize_results
from backend.app.schemas.api import OrderUpdatePayload
from backend.app.services.order_service import create_hotel_order, create_train_order, query_user_orders
from backend.app.services.travel_selection import TravelSelectionService, booking_tool_call


class MeituanFlowTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        seed_catalog()

    def setUp(self):
        with get_connection() as conn:
            self.existing_product_ids = [row[0] for row in conn.execute('SELECT id FROM products')]
        self.user = create_user('meituan-flow-' + uuid.uuid4().hex[:10], 'test-password')
        session_id = 'meituan-flow-' + uuid.uuid4().hex
        self.session = {'session_id': session_id, 'user': self.user, 'config': {'thread_id': session_id,
            'user_id': self.user['id'], 'passenger_id': self.user['passenger_id']}}
        sync_session_identity(session_id, self.user, self.session['config'])
        self.result = normalize_results('[G25 北京南→上海虹桥 2026-12-12 17:00→21:18 二等座 ¥661](https://dpurl.cn/train)',
                                        'train', {'departure_date': '2026-12-12', 'passenger_count': 1})
        self.result.update(user_id=self.user['id'], session_id=session_id)
        builder = StateGraph(State)
        builder.add_node('primary_assistant', lambda _: {'messages': [AIMessage(content='查询完成')]})
        builder.add_node('update_flight', lambda _: {'messages': [AIMessage(content='本地模拟订单操作完成')]})
        builder.add_node('update_flight_sensitive_tools', tool_node([book_train, book_flight]))
        builder.add_edge(START, 'primary_assistant')
        builder.add_edge('primary_assistant', END)
        builder.add_conditional_edges('update_flight', lambda state:
            'update_flight_sensitive_tools' if state['messages'][-1].tool_calls else END)
        builder.add_edge('update_flight_sensitive_tools', 'update_flight')
        self.graph = builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=['update_flight_sensitive_tools'])
        self.enterContext(patch.object(chat_service, 'multi_agentic_graph', self.graph))
        self.enterContext(patch('backend.app.admin.runtime.mcp_tools', return_value=[]))
        self.enterContext(patch('backend.app.services.travel_actions.approvals_enabled', return_value=True))
        self.enterContext(patch.object(chat_service, 'approvals_enabled', return_value=True))
        self.enterContext(patch('backend.app.integrations.feishu.approval_service.create_approval_instance', new=AsyncMock(return_value=None)))
        self.enterContext(patch.object(web_main, 'create_approval_instance', new=AsyncMock(return_value=None)))
        self.config = chat_service.graph_config(self.session)
        self.graph.update_state(self.config, {'messages': [AIMessage(content='查询完成')],
            'travel_searches': {self.result['search_id']: self.result}}, as_node='primary_assistant')
        self.events = []

    def tearDown(self):
        with get_connection() as conn:
            conn.execute('DELETE FROM orders WHERE user_id=%s', (self.user['id'],))
            conn.execute('DELETE FROM users WHERE id=%s', (self.user['id'],))
            conn.execute("""DELETE FROM products WHERE attributes->>'source' = 'meituan' AND id <> ALL(%s)""",
                         (self.existing_product_ids,))

    async def emit(self, event):
        self.events.append(event)

    async def action(self, action):
        return await chat_service.process_user_message(self.session, '用户操作预订卡片', emit=self.emit, booking_action=action)

    async def ready_draft(self):
        await self.action({'type': 'select', 'search_id': self.result['search_id'], 'candidate_id': self.result['candidates'][0]['candidate_id']})
        draft = self.events[-1]['draft']
        refreshed = {**self.result, 'search_id': uuid.uuid4().hex, 'query': {**self.result['query'], 'passenger_count': 2}}
        with patch('backend.app.services.travel_selection.search_travel', return_value=refreshed):
            await self.action({'type': 'update_draft', 'draft_id': draft['draft_id'], 'revision': draft['revision'],
                               'details': {'passengers': ['张三', '李四'], 'passenger_phones': ['13800138000', '13900139000']}})
        return self.events[-1]['draft']

    async def test_card_submit_pauses_then_approval_uses_frozen_price_once(self):
        draft = await self.ready_draft()
        self.assertTrue(draft['ready'])
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)
        await self.action({'type': 'submit', 'draft_id': draft['draft_id'], 'revision': draft['revision']})
        pending = get_pending_action(self.session['session_id'])
        self.assertEqual(pending['tool_calls'][0]['name'], 'book_train')
        self.assertEqual(next(iter(pending['booking_snapshots'].values()))['total_amount'], '1322.00')
        self.assertEqual(self.graph.get_state(self.config).next, ('update_flight_sensitive_tools',))
        with get_connection() as conn:
            conn.execute('UPDATE products SET price=9999 WHERE id=%s', (draft['product_id'],))
        await chat_service.process_user_decision(self.session, 'approve')
        await chat_service.process_user_decision(self.session, 'approve')
        orders = query_user_orders(self.user['id'])
        self.assertEqual(orders['total'], 1)
        self.assertEqual(orders['items'][0]['total_amount'], 1322)
        self.assertTrue(orders['items'][0]['booking_snapshot']['is_simulated'])
        reply = await self.action({'type': 'submit', 'draft_id': draft['draft_id'], 'revision': draft['revision']})
        self.assertIn('已提交过', reply)
        self.assertEqual(query_user_orders(self.user['id'])['total'], 1)

    async def test_reject_and_stale_draft_cannot_create_order(self):
        draft = await self.ready_draft()
        reply = await self.action({'type': 'submit', 'draft_id': draft['draft_id'], 'revision': draft['revision'] - 1})
        self.assertIn('已更新', reply)
        self.assertIsNone(get_pending_action(self.session['session_id']))
        await self.action({'type': 'submit', 'draft_id': draft['draft_id'], 'revision': draft['revision']})
        await chat_service.process_user_decision(self.session, 'reject')
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)

    async def test_one_model_batch_cannot_submit_the_same_draft_twice(self):
        draft = await self.ready_draft()
        self.graph.update_state(self.config, {'messages': [AIMessage(content='', tool_calls=[
            booking_tool_call(draft), booking_tool_call(draft),
        ])]}, as_node='update_flight')
        reply = await chat_service.process_user_message(self.session, '提交两次同一个草稿')
        pending = get_pending_action(self.session['session_id'])
        await chat_service.process_user_decision(self.session, 'approve')
        self.assertIsNone(pending)
        self.assertIn('同一预订草稿', reply)
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)

    def add_local_flight(self, number):
        with get_connection() as conn:
            product_id = conn.execute("""INSERT INTO products (product_code, product_type, name, price)
                VALUES (%s, 'flight', '本地航班', 900) RETURNING id""", (uuid.uuid4().hex.upper(),)).fetchone()[0]
            conn.execute("""INSERT INTO flight_products (
                product_id, flight_no, departure_airport, arrival_airport, scheduled_departure, scheduled_arrival
                ) VALUES (%s, %s, 'PKX', 'PVG', '2026-12-12T20:45:00+08:00', '2026-12-12T22:55:00+08:00')""",
                (product_id, number))
        self.addCleanup(self.delete_local_flight, product_id)
        return product_id

    @staticmethod
    def delete_local_flight(product_id):
        with get_connection() as conn:
            conn.execute('DELETE FROM products WHERE id=%s', (product_id,))

    async def select_meituan_offer_for_local_flight(self, number):
        product_id = self.add_local_flight(number)
        result = normalize_results(f'[{number} 北京·大兴→上海·浦东 2026-12-12 20:45→22:55 经济舱 每人含税￥278](https://dpurl.cn/flight)',
                                   'flight', {'departure_date': '2026-12-12'})
        result.update(user_id=self.user['id'], session_id=self.session['session_id'])
        self.graph.update_state(self.config, {'travel_searches': {result['search_id']: result}}, as_node='primary_assistant')
        await self.action({'type': 'select', 'search_id': result['search_id'], 'candidate_id': result['candidates'][0]['candidate_id']})
        self.assertEqual(self.events[-1]['draft']['product_id'], product_id)
        return product_id

    async def model_book_local_flight(self, product_id):
        call = {'id': 'local-flight-call', 'name': 'book_flight', 'args': {'flight_id': product_id}}
        self.graph.update_state(self.config, {'messages': [AIMessage(content='', tool_calls=[call])]},
                                as_node='update_flight')
        return await chat_service.process_user_message(self.session, '直接购买这班航班')

    async def test_model_cannot_omit_draft_for_meituan_selected_local_flight(self):
        product_id = await self.select_meituan_offer_for_local_flight('KN5969')
        reply = await self.model_book_local_flight(f'0{product_id}')
        self.assertIsNone(get_pending_action(self.session['session_id']))
        self.assertIn('预订草稿', reply)
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)

    async def test_unrelated_local_flight_keeps_legacy_approval_after_meituan_selection(self):
        await self.select_meituan_offer_for_local_flight('KN5969')
        other_product_id = self.add_local_flight('KN5970')
        await self.model_book_local_flight(other_product_id)
        pending = get_pending_action(self.session['session_id'])
        self.assertIsNotNone(pending)
        self.assertEqual(pending['tool_calls'][0]['args']['flight_id'], other_product_id)
        await chat_service.process_user_decision(self.session, 'approve')
        orders = query_user_orders(self.user['id'])
        self.assertEqual(orders['total'], 1)
        self.assertEqual(orders['items'][0]['total_amount'], 900)

    async def test_order_update_validates_revision_after_chat_releases_session_lock(self):
        draft = await self.ready_draft()
        stored = self.graph.get_state(self.config).values['booking_drafts'][draft['draft_id']]
        create_train_order(draft['product_id'], self.user['passenger_id'],
                           passengers=stored['details']['passengers'], booking_snapshot=stored['booking_snapshot'])
        order_id = query_user_orders(self.user['id'])['items'][0]['id']
        with get_connection() as conn:
            conn.execute('UPDATE orders SET status=3 WHERE id=%s', (order_id,))
        started, may_lock = asyncio.Event(), asyncio.Event()

        @asynccontextmanager
        async def delayed_lock(session_id):
            started.set()
            await asyncio.wait_for(may_lock.wait(), timeout=5)
            async with session_lock(session_id):
                yield

        with patch('backend.app.db.session_lock.session_lock', delayed_lock):
            pending = asyncio.create_task(web_main.request_order_update(
                order_id, OrderUpdatePayload(draft_id=draft['draft_id'], draft_revision=draft['revision']), self.session))
            await asyncio.wait_for(started.wait(), timeout=5)
            try:
                await self.action({'type': 'update_draft', 'draft_id': draft['draft_id'], 'revision': draft['revision'],
                                   'details': {'passengers': ['张三', '王五']}})
                self.assertEqual(self.events[-1]['draft']['revision'], draft['revision'] + 1)
            finally:
                may_lock.set()
            with self.assertRaises(HTTPException) as raised:
                await pending
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn('已更新', raised.exception.detail)
        self.assertIsNone(get_pending_action(self.session['session_id']))

    async def test_hotel_update_rejects_other_product_before_creating_approval(self):
        fields = {'checkin_date': '2026-12-12', 'checkout_date': '2026-12-14', 'location': '上海'}
        results = [normalize_results(f'[{name}大床房](https://dpurl.cn/room) ￥400/晚',
                                     'hotel', {**fields, 'hotel_name': name}) for name in ('甲酒店', '乙酒店')]
        for result in results:
            result.update(user_id=self.user['id'], session_id=self.session['session_id'])
        service = TravelSelectionService(self.user['id'], self.session['session_id'],
                                         {result['search_id']: result for result in results}, {})
        first, second = [service.select(result['search_id'], result['candidates'][0]['candidate_id']) for result in results]
        first, second = [service.update(draft['draft_id'], draft['revision'], {'guest_names': ['张三']})
                         for draft in (first, second)]
        create_hotel_order(first['product_id'], self.user['passenger_id'], fields['checkin_date'], fields['checkout_date'],
                           guest_names=['张三'], booking_snapshot=first['booking_snapshot'])
        order_id = query_user_orders(self.user['id'])['items'][0]['id']
        with get_connection() as conn:
            conn.execute('UPDATE orders SET status=3 WHERE id=%s', (order_id,))
        self.graph.update_state(self.config, {'travel_searches': service.searches, 'booking_drafts': service.drafts},
                                as_node='primary_assistant')
        with self.assertRaises(HTTPException) as raised:
            await web_main.request_order_update(
                order_id, OrderUpdatePayload(draft_id=second['draft_id'], draft_revision=second['revision']), self.session)
        self.assertEqual(raised.exception.status_code, 422)
        self.assertIn('原酒店', raised.exception.detail)
        self.assertIsNone(get_pending_action(self.session['session_id']))

    async def test_nonstreaming_chat_returns_and_persists_selected_draft(self):
        action = {'type': 'select', 'search_id': self.result['search_id'],
                  'candidate_id': self.result['candidates'][0]['candidate_id']}
        with patch.dict(web_main.app.dependency_overrides, {web_main.get_session_data: lambda: self.session}):
            async with AsyncClient(transport=ASGITransport(app=web_main.app), base_url='http://test') as client:
                response = await client.post('/chat', json={'message': '选择火车', 'booking_action': action})
        self.assertEqual(response.status_code, 200)
        self.assertIn('已选择产品', response.json()['response'])
        self.assertTrue(response.json().get('booking_drafts'))
        draft = response.json()['booking_drafts'][0]
        self.assertEqual(draft['revision'], 1)
        self.assertEqual(draft['candidate_id'], action['candidate_id'])
        self.assertNotIn('booking_snapshot', draft)
        self.assertEqual(get_user_session(self.session['session_id'])['chat_history'][-1]['booking_drafts'], [draft])

    async def test_result_and_draft_history_survive_reload(self):
        draft = await self.ready_draft()
        update_user_chat_history(self.session['session_id'], '查询和选择', '已准备草稿',
            result_sets=[{key: value for key, value in self.result.items() if key not in ('user_id', 'session_id')}],
            booking_drafts=[draft])
        history = get_user_session(self.session['session_id'])['chat_history'][-1]
        self.assertEqual(history['result_sets'][0]['search_id'], self.result['search_id'])
        self.assertEqual(history['booking_drafts'][0]['revision'], draft['revision'])
        self.assertNotIn('booking_snapshot', history['booking_drafts'][0])

    async def test_actual_query_tool_artifact_reaches_sse_and_checkpoint(self):
        builder = StateGraph(State)
        call = {'id': 'real-query-call', 'name': 'search_trains', 'args': {
            'query': '查询高铁', 'departure': '北京南', 'arrival': '上海虹桥', 'departure_date': '2026-12-12'}}
        builder.add_node('update_flight', lambda _: {'messages': [AIMessage(content='', tool_calls=[call])]})
        builder.add_node('update_flight_safe_tools', tool_node([search_trains]))
        builder.add_edge(START, 'update_flight')
        builder.add_edge('update_flight', 'update_flight_safe_tools')
        builder.add_edge('update_flight_safe_tools', END)
        graph = builder.compile(checkpointer=PostgresCheckpointer())
        with patch.object(chat_service, 'multi_agentic_graph', graph), patch(
                'backend.app.agents.tools.travel.search_travel', return_value=self.result):
            async for _ in chat_service.message_events('查高铁', self.config, self.emit):
                pass
        events = [event for event in self.events if event['type'] == 'travel_results']
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['result_set']['candidates'][0]['price'], '661.00')
        self.assertNotIn('user_id', events[0]['result_set'])
        self.assertIn(self.result['search_id'], graph.get_state(self.config).values['travel_searches'])
