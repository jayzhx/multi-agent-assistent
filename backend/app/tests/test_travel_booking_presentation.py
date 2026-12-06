import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from backend.app.integrations.feishu.approval_summary import build_approval_details, format_datetime
from backend.app.integrations.meituan import normalize_results
from backend.app.services.travel_selection import TravelSelectionService


class TravelBookingPresentationTests(unittest.TestCase):
    def setUp(self):
        self.result = normalize_results(
            '[G6013 长沙南→深圳北 2040-12-13 07:43→10:55 二等座 ¥376.5](https://dpurl.cn/train)',
            'train', {'departure_date': '2040-12-13', 'passenger_count': 1},
        )
        self.result.update(user_id=7, session_id='test-session')
        self.service = TravelSelectionService(7, 'test-session', {self.result['search_id']: self.result}, {})
        self.materialize = patch('backend.app.services.travel_selection.materialize_product', return_value=143)
        self.materialize.start()
        self.addCleanup(self.materialize.stop)
        self.draft = self.service.select(self.result['search_id'], self.result['candidates'][0]['candidate_id'])

    def update(self, **changes):
        return self.service.update(self.draft['draft_id'], self.draft['revision'], changes)

    def test_train_requires_contact_for_every_passenger(self):
        draft = self.update(passengers=['张三'])
        self.assertFalse(draft['ready'])
        self.assertIn('乘车人联系方式', draft['missing_fields'])

    def test_legacy_ready_draft_cannot_submit_without_contacts(self):
        draft = self.update(passengers=['张三'])
        self.service.drafts[draft['draft_id']]['ready'] = True
        with self.assertRaisesRegex(ValueError, '联系方式'):
            self.service.submit(draft['draft_id'], draft['revision'])

    def test_contacts_survive_draft_and_signed_snapshot(self):
        draft = self.update(passengers=['张三'], passenger_phones=['13800138000'])
        self.assertTrue(draft['ready'])
        self.assertEqual(draft['details']['passenger_phones'], ['13800138000'])
        self.assertEqual(draft['booking_snapshot']['passenger_phones'], ['13800138000'])

    def test_invalid_or_unmatched_contacts_are_rejected(self):
        for phones in (['bad-phone'], ['   '], ['123'], ['13800138000', '13900139000']):
            with self.subTest(phones=phones), self.assertRaises(ValueError):
                self.update(passengers=['张三'], passenger_phones=phones)

    def test_price_refresh_keeps_contacts_paired_with_names(self):
        refreshed = {**self.result, 'search_id': 'refreshed',
                     'query': {**self.result['query'], 'passenger_count': 2}}
        with patch('backend.app.services.travel_selection.search_travel', return_value=refreshed):
            draft = self.update(passengers=['张三', '李四'], passenger_phones=['13800138000', '13900139000'])
        self.assertTrue(draft['ready'])
        self.assertEqual(draft['booking_snapshot']['passenger_phones'], ['13800138000', '13900139000'])
        self.assertEqual(draft['total_amount'], '753.00')

    def test_approval_displays_ticket_type_contacts_and_formatted_times(self):
        draft = self.update(passengers=['张三'], passenger_phones=['13800138000'])
        snapshot = draft['booking_snapshot']
        detail = build_approval_details({
            'tool_calls': [{'id': 'booking', 'name': 'book_train', 'args': {}}],
            'booking_snapshots': {'booking': snapshot},
        })[0]
        fields = {field['label']: field['value'] for field in detail['fields']}
        self.assertEqual(detail['title'], '高铁票预订')
        self.assertEqual(fields['订单性质'], '高铁票')
        self.assertEqual(fields['出发'], '2040-12-13 07:43')
        self.assertEqual(fields['联系方式'], '张三：13800138000')
        self.assertEqual(fields['单价（每人）'], '人民币 376.50 元')

    def test_datetime_strings_are_converted_to_beijing_time(self):
        for value in ('2026-12-06T23:23:45.123456Z', '2026-12-06T23:23:45+00:00',
                      datetime(2026, 12, 6, 23, 23, tzinfo=timezone.utc)):
            self.assertEqual(format_datetime(value), '2026-12-07 07:23')
        self.assertEqual(format_datetime('2026-12-07'), '2026-12-07')
        self.assertEqual(format_datetime('原始备注'), '原始备注')
