import unittest
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from psycopg.types.json import Jsonb

with patch('qdrant_client.QdrantClient.get_collections', return_value=SimpleNamespace(collections=[])):
    from backend.app.agents.tools.hotels import hotels_vectordb, search_local_hotels
    from backend.app.agents.assistants.hotel_booking_assistant import book_hotel_runnable
from backend.app.admin.catalog import seed_catalog
from backend.app.admin.runtime import assistant_runnable
from backend.app.admin.storage import get_resource, save_resource
from backend.app.db.database import get_connection


class LocalHotelQuoteTests(unittest.TestCase):
    def setUp(self):
        with get_connection() as conn:
            if not conn.execute('SELECT current_database()').fetchone()[0].startswith('travel_test_'):
                self.skipTest('请通过隔离数据库测试入口运行。')
            self.name = '报价回归酒店-' + uuid.uuid4().hex[:10]
            self.product_ids = []
            for suffix, location, price, active, source in (
                ('标准大床房', '深圳龙华区', '238.50', True, 'local_catalog'),
                ('异地房', '广州天河区', '100.00', True, 'local_catalog'),
                ('同名行政区房', '海口龙华区', '100.00', True, 'local_catalog'),
                ('美团房', '深圳龙华区', '99.00', True, 'meituan'),
                ('Rolling房', '深圳龙华区', '88.00', True, 'rolling'),
                ('无价房', '深圳龙华区', '0.00', True, 'local_catalog'),
                ('停用房', '深圳龙华区', '80.00', False, 'local_catalog'),
            ):
                product_id = conn.execute('''INSERT INTO products
                    (product_code, product_type, name, price, active, attributes)
                    VALUES (%s, 'hotel', %s, %s, %s, %s) RETURNING id''',
                    (uuid.uuid4().hex.upper(), self.name + suffix, price, active, Jsonb({'source': source}))).fetchone()[0]
                self.product_ids.append(product_id)
                conn.execute('''INSERT INTO hotel_products (product_id, location, room_type, max_guests)
                    VALUES (%s, %s, %s, 2)''', (product_id, location, suffix))
        self.addCleanup(self.cleanup)
        start = datetime.now(timezone(timedelta(hours=8))).date() + timedelta(days=4)
        self.query = {'query': '查询标准大床房', 'hotel_name': self.name,
                      'location': '深圳龙华区', 'checkin_date': start.isoformat(),
                      'checkout_date': (start + timedelta(days=2)).isoformat()}
        self.enterContext(patch.object(hotels_vectordb, 'search',
                                      side_effect=AssertionError('有日期的本地报价不应依赖向量检索。')))

    def cleanup(self):
        with get_connection() as conn:
            conn.execute('DELETE FROM products WHERE id=ANY(%s)', (self.product_ids,))

    def test_dated_search_returns_exact_catalog_price_and_stay_total(self):
        result = search_local_hotels.invoke({**self.query, 'room_count': 2, 'adult_count': 3})
        self.assertEqual(len(result), 1)
        quote = result[0]
        self.assertEqual(quote['id'], self.product_ids[0])
        self.assertEqual(quote['source'], 'local_catalog')
        self.assertTrue(quote['is_simulated'])
        self.assertEqual(quote['price_basis'], 'per_room_night')
        self.assertEqual(quote['price'], '238.50')
        self.assertEqual(quote['total_amount'], '954.00')
        self.assertEqual(quote['nights'], 2)
        self.assertIn('模拟', quote['quote_notice'])
        self.assertEqual(quote['checkin_date'], self.query['checkin_date'])

    def test_source_location_price_and_active_filters_are_strict(self):
        quotes = search_local_hotels.invoke(self.query)
        self.assertEqual([item['id'] for item in quotes], [self.product_ids[0]])

    def test_requested_hotel_or_room_is_never_silently_replaced(self):
        for changes in ({'hotel_name': '不存在的酒店'}, {'room_type': '不存在的房型'}, {'location': '宝安区'}):
            with self.subTest(changes=changes):
                self.assertEqual(search_local_hotels.invoke({**self.query, **changes}), [])

    def test_capacity_and_budget_are_respected(self):
        for changes in ({'adult_count': 3}, {'max_price': 200}):
            with self.subTest(changes=changes):
                self.assertEqual(search_local_hotels.invoke({**self.query, **changes}), [])

    def test_invalid_dates_and_quantities_are_rejected(self):
        for changes in ({'checkout_date': self.query['checkin_date']}, {'checkout_date': None},
                        {'checkin_date': '2000-01-01'}, {'room_count': 0}, {'adult_count': 0},
                        {'child_count': -1}, {'limit': 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                search_local_hotels.invoke({**self.query, **changes})


class LocalHotelBindingTests(unittest.TestCase):
    def setUp(self):
        seed_catalog()

    def test_default_and_persisted_hotel_assistants_expose_catalog_quotes(self):
        state = {'messages': [], 'user_info': ''}
        for runnable in (book_hotel_runnable, assistant_runnable('book_hotel', None, state)):
            tools = {item['function']['name'] for item in runnable.last.kwargs['tools']}
            self.assertIn('search_local_hotels', tools)
            text = runnable.first.invoke(state).to_messages()[0].content
            self.assertIn('本地目录模拟报价', text)
            self.assertIn('不要要求用户重复提供已经明确的日期', text)

    def test_upgrade_preserves_custom_prompt_and_later_unbinding(self):
        agent = get_resource('agents', 'agent-book_hotel', private=True)
        self.addCleanup(save_resource, 'agents', agent, resource_id=agent['id'])
        with get_connection() as conn:
            conn.execute('''UPDATE config_resources SET data=(data-'local_hotel_quotes_version') || %s
                WHERE resource_type='agents' AND id='agent-book_hotel' ''',
                (Jsonb({'prompt': '管理员自定义酒店提示词', 'tool_ids': ['search_hotels', 'book_hotel']}),))
        seed_catalog()
        upgraded = get_resource('agents', agent['id'])
        self.assertEqual(upgraded['prompt'], '管理员自定义酒店提示词')
        self.assertIn('search_local_hotels', upgraded['tool_ids'])
        self.assertEqual(upgraded['model_id'], agent['model_id'])
        save_resource('agents', {'tool_ids': ['search_hotels', 'book_hotel']}, resource_id=agent['id'])
        seed_catalog()
        self.assertNotIn('search_local_hotels', get_resource('agents', agent['id'])['tool_ids'])
