import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch


class MeituanParsingTests(unittest.TestCase):
    def parse(self, text, product_type='train', **query):
        from backend.app.integrations.meituan import normalize_results
        return normalize_results(text, product_type, query, now=datetime(2026, 12, 6, tzinfo=timezone.utc))

    def test_train_card_keeps_exact_segment_seat_and_price(self):
        result = self.parse('[G25 北京南→上海虹桥 12.12 17:00→21:18 总4h18m 二等座 ¥661](http://dpurl.cn/example)', departure_date='2026-12-12')
        item = result['candidates'][0]
        self.assertTrue(item['bookable'])
        self.assertEqual(item['price'], '661.00')
        self.assertEqual(item['details']['departure_station'], '北京南')
        self.assertEqual(item['details']['scheduled_arrival'], '2026-12-12T21:18:00+08:00')
        self.assertEqual(item['details']['seat_type'], '二等座')
        self.assertEqual(result['expires_at'], '2026-12-06T00:15:00+00:00')

    def test_flight_requires_unambiguous_tax_basis_and_real_airport(self):
        text = '[中国联航KN5977 北京·大兴→上海·浦东 2026-12-12 20:45→22:55 经济舱 每人含税¥278](https://dpurl.cn/flight)'
        item = self.parse(text, 'flight')['candidates'][0]
        self.assertTrue(item['bookable'])
        self.assertEqual(item['details']['departure_airport'], 'PKX')
        self.assertEqual(item['details']['arrival_airport'], 'PVG')
        unpriced = self.parse(text.replace('每人含税', ''), 'flight')['candidates'][0]
        self.assertFalse(unpriced['bookable'])

    def test_flight_cannot_book_when_taxes_are_excluded_or_partial(self):
        for taxes, bookable in (('不含税', False), ('仅含机建', False), ('仅含燃油', False),
                                ('含税但燃油另计', False), ('含税、不含机建', False), ('含机建及燃油费', True),
                                ('含税，燃油附加费需另付', False), ('含税，机建费需要另行支付', False)):
            with self.subTest(taxes=taxes):
                text = f'[中国联航KN5977 北京·大兴→上海·浦东 2026-12-12 20:45→22:55 经济舱 每人¥278 {taxes}](https://dpurl.cn/flight)'
                item = self.parse(text, 'flight')['candidates'][0]
                self.assertEqual(item['bookable'], bookable)

    def test_hotel_masked_card_cannot_be_repaired_by_generated_explanation(self):
        text = '[费尔蒙大床房[无早不可取消]](https://dpurl.cn/room) 2晚共￥46XX\n每晚价格：2345元，两晚总价：4690元'
        item = self.parse(text, 'hotel', hotel_name='上海和平饭店', location='上海', checkin_date='2026-12-12', checkout_date='2026-12-14')['candidates'][0]
        self.assertFalse(item['bookable'])
        self.assertIn('脱敏', ' '.join(item['blocking_reasons']))

    def test_hotel_exact_stay_price_keeps_price_basis(self):
        item = self.parse('[商务大床房[含早]](https://dpurl.cn/room) 每间2晚共￥841.00', 'hotel', hotel_name='测试酒店', location='上海', checkin_date='2026-12-12', checkout_date='2026-12-14')['candidates'][0]
        self.assertTrue(item['bookable'])
        self.assertEqual(item['price_basis'], 'per_room_stay')
        self.assertEqual(item['price'], '841.00')

    def test_masking_stars_survive_but_paired_markdown_does_not_hide_exact_price(self):
        for quoted_price, expected_price in (('￥46**', None), ('￥46XX', None), ('**￥46**', '46.00')):
            with self.subTest(quoted_price=quoted_price):
                result = self.parse(f'[**商务大床房**](https://dpurl.cn/room) 每间每晚 {quoted_price}', 'hotel',
                                    hotel_name='测试酒店', location='上海',
                                    checkin_date='2026-12-12', checkout_date='2026-12-14')
                item = result['candidates'][0]
                self.assertEqual(item['price'], expected_price)
                self.assertEqual(item['bookable'], expected_price is not None)
                if expected_price is None:
                    self.assertIn('脱敏', ' '.join(item['blocking_reasons']))

    def test_hotel_explicit_stay_period_must_match_query(self):
        for heading, quote, matched in (
            ('', '每间2晚共￥841.00', False),
            ('**12月11日**入住、**12月14日**退房（共3晚）\n', '每间3晚共￥841.00', False),
            ('', '入住日期：2026-12-12、退房日期：2026-12-14，￥841.00/晚', False),
            ('**12月12日**入住、**12月15日**退房（共3晚）\n', '**每间3晚共￥841.00**', True),
        ):
            with self.subTest(heading=heading, quote=quote):
                result = self.parse(f'{heading}[商务大床房](https://dpurl.cn/room) {quote}', 'hotel',
                                    hotel_name='测试酒店', location='上海',
                                    checkin_date='2026-12-12', checkout_date='2026-12-15')
                self.assertEqual(result['candidates'][0]['bookable'], matched)

    def test_hotel_dates_without_colons_must_match_even_when_nights_match(self):
        for dates, matched in (('入住12月11日，退房12月13日', False), ('入住12月12日，退房12月14日', True),
                               ('入住12月12日，退房12月13日', False)):
            with self.subTest(dates=dates):
                result = self.parse(f'[商务大床房](https://dpurl.cn/room) {dates} 每间2晚共￥841.00', 'hotel',
                                    hotel_name='测试酒店', location='上海',
                                    checkin_date='2026-12-12', checkout_date='2026-12-14')
                self.assertEqual(result['candidates'][0]['bookable'], matched)

    def test_from_price_conflict_and_wrong_route_are_blocked(self):
        for price in ('¥661起', '¥661（另报价¥700）'):
            with self.subTest(price=price):
                item = self.parse(f'[G25 北京南→上海虹桥 12.12 17:00→21:18 二等座 {price}](https://dpurl.cn/a)', departure_date='2026-12-12')['candidates'][0]
                self.assertFalse(item['bookable'])
        result = self.parse('[G25 北京南→上海虹桥 12.12 17:00→21:18 二等座 ¥661](https://dpurl.cn/a)', departure_date='2026-12-12', departure='广州南')
        self.assertEqual(result['candidates'], [])

    def test_success_refusal_does_not_become_a_product(self):
        result = self.parse('很抱歉～你说的这个小团不太了解呢，不如我们聊聊旅行怎么样。')
        self.assertEqual(result['candidates'], [])
        self.assertEqual(result['raw_text'], '很抱歉～你说的这个小团不太了解呢，不如我们聊聊旅行怎么样。')

    def test_cli_uses_argv_and_private_environment(self):
        from backend.app.integrations.meituan import MeituanTravelClient
        from types import SimpleNamespace
        client = MeituanTravelClient(token='test-token', cli_path=__file__, node_path='node')
        with patch('backend.app.integrations.meituan.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=json.dumps({'status': 'success', 'data': '查询结果'}), stderr='')) as run:
            self.assertEqual(client.query("上海酒店'; bad-command", city='上海'), '查询结果')
        args, kwargs = run.call_args
        self.assertIsInstance(args[0], list)
        self.assertIn("上海酒店'; bad-command", args[0])
        self.assertNotIn('test-token', str(args[0]))
        self.assertEqual(kwargs['env']['MEITUAN_HT_TOKEN'], 'test-token')
        self.assertFalse(kwargs.get('shell', False))

    def test_cli_auth_error_is_safe(self):
        from backend.app.integrations.meituan import MeituanTravelClient, MeituanQueryError
        from types import SimpleNamespace
        client = MeituanTravelClient(token='secret-token', cli_path=__file__, node_path='node')
        with patch('backend.app.integrations.meituan.subprocess.run', return_value=SimpleNamespace(returncode=3, stdout='', stderr='secret-token unauthorized')):
            with self.assertRaises(MeituanQueryError) as raised:
                client.query('上海酒店', city='上海')
        self.assertNotIn('secret-token', str(raised.exception))


class BookingQuoteTests(unittest.TestCase):
    def test_signed_fractional_cent_or_overflow_quote_is_rejected(self):
        from backend.app.services.travel_quotes import seal_booking_snapshot, validate_booking_snapshot
        for amount in ('1.001', '10000000000.00', 'NaN', 'Infinity'):
            with self.subTest(amount=amount):
                snapshot = seal_booking_snapshot({'source': 'meituan', 'is_simulated': True, 'user_id': 7,
                    'product_type': 'train', 'product_id': 11, 'unit_price': amount, 'total_amount': amount})
                with self.assertRaises(ValueError):
                    validate_booking_snapshot(snapshot, user_id=7, product_type='train', product_id=11)

    def test_signed_snapshot_rejects_changed_price_or_user(self):
        from backend.app.services.travel_quotes import seal_booking_snapshot, validate_booking_snapshot
        snapshot = seal_booking_snapshot({'source': 'meituan', 'is_simulated': True, 'user_id': 7, 'product_type': 'train', 'product_id': 11, 'unit_price': '661.00', 'total_amount': '1322.00', 'passengers': ['张三', '李四']})
        self.assertEqual(validate_booking_snapshot(snapshot, user_id=7, product_type='train', product_id=11)['total_amount'], '1322.00')
        for invalid in ({**snapshot, 'total_amount': '1.00'}, {**snapshot, 'user_id': 8}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    validate_booking_snapshot(invalid, user_id=7, product_type='train', product_id=11)
