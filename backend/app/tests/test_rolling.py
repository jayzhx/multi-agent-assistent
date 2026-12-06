import copy
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch


ROLLING_QUERY = {'location': '深圳龙华区', 'place': '龙华区 深圳', 'place_type': '区/县',
                 'checkin_date': '2026-12-10', 'checkout_date': '2026-12-12',
                 'room_count': 2, 'adult_count': 1, 'child_count': 0, 'limit': 3}
ROLLING_SEARCH = {'success': True, 'code': 2000, 'hotelInformationList': [{
    'hotelId': 1036244, 'name': '康铂测试酒店', 'address': '深圳龙华区测试路',
    'bookingUrl': 'https://rollinggo.cn/pages/hotel/detail/index?id=1036244',
    'price': {'hasPrice': True, 'currency': 'CNY', 'lowestPrice': 262.5,
              'message': '2晚总价：525CNY（约262.5CNY/晚）'}}]}
ROLLING_DETAIL = {'success': True, 'hotelId': 1036244, 'name': '康铂测试酒店',
                  'checkIn': '2026-12-10', 'checkOut': '2026-12-12',
                  'bookingUrl': 'https://rollinggo.cn/pages/hotel/detail/index?id=1036244',
                  'roomRatePlans': [{'roomName': '标准大床房', 'ratePlanId': 'rate-1',
                    'ratePlanName': '标准大床房含单早', 'averagePrice': 263, 'currency': 'CNY',
                    'mealAmount': 1, 'mealTypeStr': '含早餐', 'isOnRequest': True,
                    'cancelable': False, 'cancelPolicy': '不可免费取消',
                    'roomInfo': {'maxOccupancy': 2}}]}


class RollingClientTests(unittest.TestCase):
    def test_client_uses_readonly_mcp_tools_and_structured_content(self):
        from backend.app.integrations.rolling import RollingHotelClient
        rpc = AsyncMock(return_value={'structuredContent': ROLLING_SEARCH})
        with patch('backend.app.integrations.rolling.mcp_rpc', rpc):
            result = RollingHotelClient(api_key='test-rolling-key').call('searchHotels', {'place': '深圳 中国'})
        self.assertEqual(result, ROLLING_SEARCH)
        connection, method, params = rpc.call_args.args
        self.assertEqual(connection['url'], 'https://mcp.rollinggo.cn/mcp')
        self.assertEqual(connection['credential'], 'test-rolling-key')
        self.assertEqual(method, 'tools/call')
        self.assertEqual(params['name'], 'searchHotels')

    def test_text_json_is_supported_without_structured_content(self):
        from backend.app.integrations.rolling import RollingHotelClient
        with patch('backend.app.integrations.rolling.mcp_rpc', AsyncMock(return_value={
                'content': [{'type': 'text', 'text': json.dumps(ROLLING_SEARCH)}]})):
            self.assertEqual(RollingHotelClient(api_key='test-key').call('searchHotels', {})['code'], 2000)

    def test_remote_errors_do_not_echo_credentials(self):
        from backend.app.integrations.rolling import RollingHotelClient
        with patch('backend.app.integrations.rolling.mcp_rpc', AsyncMock(side_effect=ValueError('private-key'))):
            with self.assertRaises(ValueError) as raised:
                RollingHotelClient(api_key='private-key').call('searchHotels', {})
        self.assertNotIn('private-key', str(raised.exception))

    def test_write_tools_and_missing_credentials_are_rejected(self):
        from backend.app.integrations.rolling import RollingHotelClient
        for key, tool in (('', 'searchHotels'), ('test-key', 'createOrder')):
            with self.subTest(tool=tool), self.assertRaises(ValueError):
                RollingHotelClient(api_key=key).call(tool, {})


class RollingQuoteTests(unittest.TestCase):
    def parse(self, payload, **query):
        from backend.app.integrations.rolling import normalize_rolling_results
        return normalize_rolling_results(payload, {**ROLLING_QUERY, **query},
                                         now=datetime(2026, 12, 6, tzinfo=timezone.utc))

    def test_search_price_is_numeric_but_requires_room_selection(self):
        result = self.parse(ROLLING_SEARCH)
        candidate = result['candidates'][0]
        self.assertEqual(result['source'], 'rolling')
        self.assertEqual(candidate['price'], '262.50')
        self.assertFalse(candidate['bookable'])
        self.assertEqual(candidate['details']['rolling_hotel_id'], 1036244)

    def test_room_average_is_an_explicit_local_simulation_basis(self):
        result = self.parse(ROLLING_DETAIL, rolling_hotel_id=1036244)
        candidate = result['candidates'][0]
        self.assertTrue(candidate['bookable'])
        self.assertEqual(candidate['source'], 'rolling')
        self.assertEqual(candidate['price'], '263.00')
        self.assertEqual(candidate['price_basis'], 'per_room_night')
        self.assertEqual(candidate['details']['rolling_rate_plan_id'], 'rate-1')
        self.assertEqual(candidate['details']['pricing_mode'], 'average_price_simulation')
        self.assertTrue(candidate['details']['is_on_request'])
        self.assertIn('模拟', candidate['quote_notice'])
        self.assertIn('税费', candidate['quote_notice'])

    def test_bad_price_currency_or_rate_identity_cannot_be_booked(self):
        for change in ({'averagePrice': None}, {'averagePrice': 0}, {'averagePrice': 'NaN'},
                       {'currency': 'USD'}, {'ratePlanId': ''}):
            with self.subTest(change=change):
                payload = copy.deepcopy(ROLLING_DETAIL)
                payload['roomRatePlans'][0].update(change)
                self.assertFalse(self.parse(payload)['candidates'][0]['bookable'])

    def test_mismatched_dates_or_hotel_cannot_be_booked(self):
        for change in ({'checkIn': '2026-12-11'}, {'checkOut': '2026-12-13'}, {'hotelId': 999}):
            with self.subTest(change=change):
                self.assertFalse(self.parse({**ROLLING_DETAIL, **change}, rolling_hotel_id=1036244)
                                 ['candidates'][0]['bookable'])

    def test_hotel_search_uses_rolling_and_transport_still_uses_meituan(self):
        from backend.app.services.travel_selection import search_travel
        with patch('backend.app.integrations.rolling.RollingHotelClient.call', return_value=ROLLING_SEARCH) as rolling, \
             patch('backend.app.services.travel_selection.MeituanTravelClient.query', return_value='无航班') as meituan:
            result = search_travel('hotel', ROLLING_QUERY, 7, 'rolling-session')
            self.assertEqual(result['source'], 'rolling')
            meituan.assert_not_called()
            self.assertEqual(rolling.call_args.args[0], 'searchHotels')
            arguments = rolling.call_args.args[1]
            self.assertEqual(arguments['place'], '龙华区 深圳')
            self.assertEqual(arguments['checkInParam']['stayNights'], 2)
            search_travel('flight', {'departure': '深圳', 'arrival': '北京', 'departure_date': '2026-12-10'}, 7, 'rolling-session')
            meituan.assert_called_once()

    def test_room_query_keeps_supplier_hotel_id_and_occupancy(self):
        from backend.app.services.travel_selection import search_travel
        with patch('backend.app.integrations.rolling.RollingHotelClient.call', return_value=ROLLING_DETAIL) as rolling:
            result = search_travel('hotel', {**ROLLING_QUERY, 'rolling_hotel_id': 1036244,
                                           'hotel_name': '康铂测试酒店'}, 7, 'rolling-session')
        tool, arguments = rolling.call_args.args
        self.assertEqual(tool, 'getHotelDetail')
        self.assertEqual(arguments['hotelId'], 1036244)
        self.assertEqual(arguments['occupancyParam']['roomCount'], 2)
        self.assertEqual(arguments['occupancyParam']['adultCount'], 1)
        self.assertTrue(result['candidates'][0]['bookable'])

    def test_missing_dates_or_child_ages_do_not_trigger_default_date_queries(self):
        from backend.app.services.travel_selection import search_travel
        for change in ({'checkout_date': None}, {'checkin_date': None}, {'child_count': 1}):
            with self.subTest(change=change), patch('backend.app.integrations.rolling.RollingHotelClient.call') as call:
                with self.assertRaises(ValueError):
                    search_travel('hotel', {**ROLLING_QUERY, **change}, 7, 'rolling-session')
                call.assert_not_called()

    def test_same_room_name_does_not_merge_different_rolling_rate_plans(self):
        from backend.app.services.travel_selection import TravelSelectionService
        candidate = self.parse(ROLLING_DETAIL)['candidates'][0]
        other = copy.deepcopy(candidate)
        other['details']['rolling_rate_plan_id'] = 'different-rate'
        self.assertFalse(TravelSelectionService.same_offer(candidate, other))
