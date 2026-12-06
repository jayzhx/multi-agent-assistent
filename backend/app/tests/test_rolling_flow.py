import copy
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage
from langgraph.graph import END, START, StateGraph

with patch('qdrant_client.QdrantClient.get_collections', return_value=SimpleNamespace(collections=[])):
    from backend.app.services import chat_service
    from backend.app.agents.tools.hotels import book_hotel
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import tool_node
from backend.app.core.auth_manager import create_user
from backend.app.core.state import State
from backend.app.db.checkpoints import PostgresCheckpointer
from backend.app.db.database import get_connection
from backend.app.db.user_data_manager import get_pending_action, sync_session_identity
from backend.app.services.order_service import create_hotel_order, get_order_detail, query_user_orders
from backend.app.services.travel_selection import search_travel
from backend.app.tests.test_rolling import ROLLING_DETAIL, ROLLING_QUERY, ROLLING_SEARCH


class RollingHotelFlowTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        seed_catalog()

    def setUp(self):
        with get_connection() as conn:
            self.assertTrue(conn.execute('SELECT current_database()').fetchone()[0].startswith('travel_test_'))
            self.previous_products = [row[0] for row in conn.execute('SELECT id FROM products')]
        self.user = create_user('rolling-flow-' + uuid.uuid4().hex[:10], 'test-password')
        session_id = 'rolling-flow-' + uuid.uuid4().hex
        self.session = {'session_id': session_id, 'user': self.user, 'config': {
            'thread_id': session_id, 'user_id': self.user['id'], 'passenger_id': self.user['passenger_id']}}
        sync_session_identity(session_id, self.user, self.session['config'])
        self.detail = copy.deepcopy(ROLLING_DETAIL)
        self.enterContext(patch('backend.app.integrations.rolling.RollingHotelClient.call',
            side_effect=lambda name, arguments: self.detail if name == 'getHotelDetail' else ROLLING_SEARCH))
        self.search = search_travel('hotel', ROLLING_QUERY, self.user['id'], session_id)
        builder = StateGraph(State)
        builder.add_node('primary_assistant', lambda _: {'messages': [AIMessage(content='查询完成')]})
        builder.add_node('book_hotel', lambda _: {'messages': [AIMessage(content='本地模拟订单操作完成')]})
        builder.add_node('book_hotel_sensitive_tools', tool_node([book_hotel]))
        builder.add_edge(START, 'primary_assistant')
        builder.add_edge('primary_assistant', END)
        builder.add_conditional_edges('book_hotel', lambda state:
            'book_hotel_sensitive_tools' if state['messages'][-1].tool_calls else END)
        builder.add_edge('book_hotel_sensitive_tools', 'book_hotel')
        self.graph = builder.compile(checkpointer=PostgresCheckpointer(), interrupt_before=['book_hotel_sensitive_tools'])
        self.enterContext(patch.object(chat_service, 'multi_agentic_graph', self.graph))
        self.enterContext(patch('backend.app.admin.runtime.mcp_tools', return_value=[]))
        self.enterContext(patch('backend.app.services.travel_actions.approvals_enabled', return_value=True))
        self.enterContext(patch.object(chat_service, 'approvals_enabled', return_value=True))
        self.enterContext(patch('backend.app.integrations.feishu.approval_service.create_approval_instance',
                                new=AsyncMock(return_value=None)))
        self.config = chat_service.graph_config(self.session)
        self.graph.update_state(self.config, {'messages': [AIMessage(content='查询完成')],
            'travel_searches': {self.search['search_id']: self.search}}, as_node='primary_assistant')
        self.events = []

    def tearDown(self):
        with get_connection() as conn:
            conn.execute('DELETE FROM orders WHERE user_id=%s', (self.user['id'],))
            conn.execute('DELETE FROM users WHERE id=%s', (self.user['id'],))
            conn.execute("DELETE FROM products WHERE attributes->>'source'='rolling' AND id<>ALL(%s)",
                         (self.previous_products,))

    async def emit(self, event):
        self.events.append(event)

    async def action(self, action):
        return await chat_service.process_user_message(self.session, '操作酒店预订', emit=self.emit, booking_action=action)

    async def ready_draft(self):
        await self.action({'type': 'select', 'search_id': self.search['search_id'],
                           'candidate_id': self.search['candidates'][0]['candidate_id']})
        rooms = self.events[-1]['result_set']
        self.assertEqual(rooms['source'], 'rolling')
        await self.action({'type': 'select', 'search_id': rooms['search_id'],
                           'candidate_id': rooms['candidates'][0]['candidate_id']})
        draft = self.events[-1]['draft']
        await self.action({'type': 'update_draft', 'draft_id': draft['draft_id'], 'revision': draft['revision'],
                           'details': {'guest_names': ['张三', '李四']}})
        return self.events[-1]['draft']

    async def test_rolling_search_room_draft_approval_and_frozen_local_order(self):
        draft = await self.ready_draft()
        self.assertTrue(draft['ready'])
        self.assertEqual(draft['source'], 'rolling')
        self.assertIn('模拟', draft['quote_notice'])
        self.assertEqual(draft['total_amount'], '1052.00')
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)
        await self.action({'type': 'submit', 'draft_id': draft['draft_id'], 'revision': draft['revision']})
        pending = get_pending_action(self.session['session_id'])
        snapshot = next(iter(pending['booking_snapshots'].values()))
        self.assertEqual(snapshot['source'], 'rolling')
        self.assertEqual(snapshot['rolling_rate_plan_id'], 'rate-1')
        with get_connection() as conn:
            attributes = conn.execute('SELECT attributes FROM products WHERE id=%s', (draft['product_id'],)).fetchone()[0]
            conn.execute('UPDATE products SET price=9999 WHERE id=%s', (draft['product_id'],))
        self.assertEqual(attributes['source'], 'rolling')
        await chat_service.process_user_decision(self.session, 'approve')
        orders = query_user_orders(self.user['id'])
        self.assertEqual(orders['total'], 1)
        order = get_order_detail(self.user['id'], orders['items'][0]['id'])
        self.assertEqual(order['total_amount'], 1052)
        self.assertEqual(order['detail']['unit_price'], 263)
        self.assertEqual(order['detail']['room_count'], 2)
        self.assertEqual(order['detail']['checkin_date'], '2026-12-10')
        self.assertEqual(order['booking_snapshot']['source'], 'rolling')
        self.assertTrue(order['booking_snapshot']['is_simulated'])

    async def test_rolling_product_cannot_use_unsigned_local_catalog_order_path(self):
        draft = await self.ready_draft()
        with self.assertRaises(ValueError):
            create_hotel_order(draft['product_id'], self.user['passenger_id'], '2026-12-10', '2026-12-12')
        self.assertEqual(query_user_orders(self.user['id'])['total'], 0)

    async def test_changed_dates_requery_same_supplier_hotel_and_rate(self):
        draft = await self.ready_draft()
        self.detail['checkIn'], self.detail['checkOut'] = '2026-12-13', '2026-12-15'
        self.detail['roomRatePlans'][0]['averagePrice'] = 300
        await self.action({'type': 'update_draft', 'draft_id': draft['draft_id'], 'revision': draft['revision'],
                           'details': {'checkin_date': '2026-12-13', 'checkout_date': '2026-12-15'}})
        updated = self.events[-1]['draft']
        self.assertTrue(updated['ready'])
        self.assertEqual(updated['total_amount'], '1200.00')
