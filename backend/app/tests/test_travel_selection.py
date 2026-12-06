import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch


class TravelSelectionTests(unittest.TestCase):
    def setUp(self):
        from backend.app.integrations.meituan import normalize_results
        self.result = normalize_results('[G25 北京南→上海虹桥 2026-12-12 17:00→21:18 二等座 ¥661](https://dpurl.cn/train)', 'train', {'departure_date': '2026-12-12'})
        self.result.update(user_id=7, session_id='session-7')

    def service(self, user_id=7, session_id='session-7'):
        from backend.app.services.travel_selection import TravelSelectionService
        return TravelSelectionService(user_id, session_id, {self.result['search_id']: self.result}, {})

    def select(self, service):
        with patch('backend.app.services.travel_selection.materialize_product', return_value=11):
            return service.select(self.result['search_id'], self.result['candidates'][0]['candidate_id'])

    def test_selected_product_is_not_ready_without_passengers(self):
        service = self.service()
        draft = self.select(service)
        self.assertFalse(draft['ready'])
        self.assertIn('乘客姓名', draft['missing_fields'])

    def test_two_passengers_produce_exact_signed_total(self):
        from backend.app.services.travel_quotes import validate_booking_snapshot
        service = self.service()
        draft = self.select(service)
        refreshed = {**self.result, 'search_id': 'refreshed-search'}
        with patch('backend.app.services.travel_selection.search_travel', return_value=refreshed), patch('backend.app.services.travel_selection.materialize_product', return_value=11):
            draft = service.update(draft['draft_id'], draft['revision'], {
                'passengers': ['张三', '李四'], 'passenger_phones': ['13800000000', '13900000000']})
        self.assertTrue(draft['ready'])
        self.assertEqual(draft['total_amount'], '1322.00')
        snapshot = service.submit(draft['draft_id'], draft['revision'])['booking_snapshot']
        self.assertEqual(validate_booking_snapshot(snapshot, user_id=7, product_type='train', product_id=11)['passengers'], ['张三', '李四'])

    def test_cross_user_or_session_selection_is_rejected(self):
        for user_id, session_id in ((8, 'session-7'), (7, 'other-session')):
            with self.subTest(user_id=user_id, session_id=session_id):
                with self.assertRaises(ValueError):
                    self.select(self.service(user_id, session_id))

    def test_expired_and_masked_candidate_cannot_submit(self):
        self.result['expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError):
            self.select(self.service())
        self.result['expires_at'] = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
        self.result['candidates'][0].update(bookable=False, price=None, blocking_reasons=['价格已脱敏'])
        service = self.service()
        draft = self.select(service)
        with self.assertRaises(ValueError):
            service.submit(draft['draft_id'], draft['revision'])

    def test_client_cannot_supply_price_or_replay_old_revision(self):
        service = self.service()
        draft = self.select(service)
        with self.assertRaises(ValueError):
            service.update(draft['draft_id'], draft['revision'], {'total_amount': '1.00'})
        with self.assertRaises(ValueError):
            service.submit(draft['draft_id'], draft['revision'] - 1)

    def test_hotel_stay_total_is_not_multiplied_by_nights_twice(self):
        from backend.app.integrations.meituan import normalize_results
        self.result = normalize_results('[商务大床房[含早]](https://dpurl.cn/room) 每间2晚共￥841.00', 'hotel', {'hotel_name': '测试酒店', 'location': '上海', 'checkin_date': '2026-12-12', 'checkout_date': '2026-12-14'})
        self.result.update(user_id=7, session_id='session-7')
        service = self.service()
        draft = self.select(service)
        with patch('backend.app.services.travel_selection.search_travel', return_value={**self.result, 'search_id': 'hotel-refreshed'}), patch('backend.app.services.travel_selection.materialize_product', return_value=11):
            draft = service.update(draft['draft_id'], draft['revision'], {'room_count': 2, 'guest_names': ['张三', '李四'], 'adult_count': 2})
        self.assertTrue(draft['ready'])
        self.assertEqual(draft['total_amount'], '1682.00')
        self.assertEqual(draft['booking_snapshot']['unit_price'], '420.50')

    def test_hotel_refresh_requires_reselection_when_two_offers_share_a_label(self):
        from backend.app.integrations.meituan import normalize_results
        query = {'hotel_name': '测试酒店', 'location': '上海', 'checkin_date': '2026-12-12', 'checkout_date': '2026-12-14'}
        before = ['[费尔蒙套房](https://dpurl.cn/offer-a) ￥510/晚', '[费尔蒙套房](https://dpurl.cn/offer-b) ￥650/晚']
        self.result = normalize_results('\n'.join(before), 'hotel', query)
        self.result.update(user_id=7, session_id='session-7')
        service = self.service()
        with patch('backend.app.services.travel_selection.materialize_product', return_value=11):
            selected = service.select(self.result['search_id'], self.result['candidates'][1]['candidate_id'])
            for cards in (before[::-1], before[:1]):
                with self.subTest(cards=cards):
                    refreshed = normalize_results('\n'.join(cards), 'hotel', {**query, 'adult_count': 2})
                    refreshed.update(user_id=7, session_id='session-7')
                    with patch('backend.app.services.travel_selection.search_travel', return_value=refreshed):
                        with self.assertRaisesRegex(ValueError, '重新.*选择'):
                            service.update(selected['draft_id'], selected['revision'], {'adult_count': 2, 'guest_names': ['张三', '李四']})
            self.assertEqual(service.draft(selected['draft_id'], selected['revision'])['source_url'], 'https://dpurl.cn/offer-b')

    def test_refresh_replaces_the_display_title_and_snapshot_alongside_price_and_time(self):
        from backend.app.integrations.meituan import normalize_results
        service = self.service()
        draft = self.select(service)
        new_title = 'G25 北京南→上海虹桥 2026-12-13 18:00→22:18 二等座 ¥700'
        refreshed = normalize_results(f'[{new_title}](https://dpurl.cn/train-new)', 'train', {'departure_date': '2026-12-13'})
        refreshed.update(user_id=7, session_id='session-7')
        with patch('backend.app.services.travel_selection.search_travel', return_value=refreshed), patch(
                'backend.app.services.travel_selection.materialize_product', return_value=12):
            draft = service.update(draft['draft_id'], draft['revision'], {
                'departure_date': '2026-12-13', 'passengers': ['张三'], 'passenger_phones': ['13800000000']})
        snapshot = service.submit(draft['draft_id'], draft['revision'])['booking_snapshot']
        self.assertEqual(draft['title'], new_title)
        self.assertEqual(snapshot['title'], new_title)
        self.assertEqual(snapshot['service_start_at'], '2026-12-13T18:00:00+08:00')
        self.assertEqual(snapshot['service_end_at'], '2026-12-13T22:18:00+08:00')
        self.assertEqual(snapshot['total_amount'], '700.00')

    def test_room_type_change_explicitly_requires_a_new_offer_selection(self):
        service = self.service()
        draft = self.select(service)
        with self.assertRaisesRegex(ValueError, '重新查询.*选择.*套餐'):
            service.update(draft['draft_id'], draft['revision'], {'room_type': '其他房型'})
