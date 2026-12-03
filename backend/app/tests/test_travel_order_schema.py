import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

from backend.app.services import order_service


class TravelOrderSchemaTests(unittest.TestCase):
    def test_each_new_submission_gets_a_new_idempotency_key(self):
        first = order_service.build_order_identifiers('flight', 7, [11])
        second = order_service.build_order_identifiers('flight', 7, [11])
        self.assertNotEqual(first['idempotency_key'], second['idempotency_key'])

    def test_money_is_serialized_in_yuan(self):
        self.assertEqual(order_service.serialize_value(Decimal('299.50')), 299.5)

    def test_user_identity_uses_numeric_user_id_without_passenger_column(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (7, 'traveler')
        result = order_service.get_user_by_passenger_id(cursor, 'user-7')
        self.assertEqual(result['id'], 7)
        self.assertEqual(cursor.execute.call_args.args[1], (7,))
        self.assertNotIn('passenger_id', cursor.execute.call_args.args[0])

    def test_unconfigured_zero_price_cannot_be_booked(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = (11, 'Flight', Decimal('0.00'), {})
        with self.assertRaisesRegex(ValueError, '尚未配置价格'):
            order_service.get_product(cursor, 'flight', 11)

    def test_trip_is_rejected_without_database_access(self):
        with patch.object(order_service, 'get_connection') as connection:
            with self.assertRaisesRegex(ValueError, '暂不支持'):
                order_service.create_trip_order(1, 'user-7')
            connection.assert_not_called()

    def test_flight_confirmation_does_not_issue_a_ticket(self):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [
            (7, 'traveler'),
            (11, 'Flight', Decimal('299.50'), {}),
            ('CZ1001', 'SZX', 'PEK', datetime(2030, 1, 1, tzinfo=timezone.utc), datetime(2030, 1, 2, tzinfo=timezone.utc)),
            (42, 'ORD-42', 3),
        ]
        connection = MagicMock()
        connection.__enter__.return_value.cursor.return_value.__enter__.return_value = cursor
        with patch.object(order_service, 'get_connection', return_value=connection):
            result = order_service.create_flight_order(11, 'user-7')
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        flight_insert = next(sql for sql in statements if 'INSERT INTO flight_orders' in sql)
        self.assertIn("'pending'", flight_insert)
        self.assertIn('尚未出票', result)
        self.assertFalse(any('supplier' in sql for sql in statements))


if __name__ == '__main__':
    unittest.main()
