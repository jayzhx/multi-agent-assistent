import unittest
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection
from backend.app.services import order_service
from backend.app.services.travel_quotes import seal_booking_snapshot


class MeituanOrderTests(unittest.TestCase):
    def setUp(self):
        self.suffix = uuid.uuid4().hex[:10]
        self.product_ids = []
        with get_connection() as conn:
            if not conn.execute("SELECT current_database()").fetchone()[0].startswith("travel_test_"):
                self.skipTest("请通过 backend.app.scripts.run_tests 在隔离数据库运行。")
            self.user_id = conn.execute(
                "INSERT INTO users (username, password) VALUES (%s, 'test') RETURNING id",
                (self.suffix,),
            ).fetchone()[0]
        self.passenger_id = f"user-{self.user_id}"
        self.addCleanup(self.cleanup_orders)

    def cleanup_orders(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM orders WHERE user_id = %s", (self.user_id,))
            conn.execute("DELETE FROM users WHERE id = %s", (self.user_id,))
            conn.execute("DELETE FROM products WHERE id = ANY(%s)", (self.product_ids,))

    def create_product(self, product_type, *, meituan=False):
        with get_connection() as conn:
            product_id = conn.execute(
                """INSERT INTO products (product_code, product_type, name, price, attributes)
                   VALUES (%s, %s, '测试产品', 900, %s) RETURNING id""",
                (f"TEST-{self.suffix.upper()}-{len(self.product_ids)}", product_type,
                 Jsonb({"source": "meituan"} if meituan else {})),
            ).fetchone()[0]
            if product_type == "flight":
                conn.execute(
                    """INSERT INTO flight_products (product_id, flight_no, departure_airport, arrival_airport,
                         scheduled_departure, scheduled_arrival)
                       VALUES (%s, %s, 'SZX', 'PEK', '2040-05-20T08:00+08:00', '2040-05-20T10:00+08:00')""",
                    (product_id, f"CZ{self.suffix}"),
                )
            elif product_type == "hotel":
                conn.execute(
                    "INSERT INTO hotel_products (product_id, location, room_type) VALUES (%s, '深圳', '标准间')",
                    (product_id,),
                )
            else:
                conn.execute(
                    """INSERT INTO train_products (product_id, train_no, departure_station, arrival_station,
                         scheduled_departure, scheduled_arrival)
                       VALUES (%s, %s, '深圳北', '广州南', '2040-05-20T08:00+08:00', '2040-05-20T10:00+08:00')""",
                    (product_id, f"G{self.suffix}{len(self.product_ids)}"),
                )
        self.product_ids.append(product_id)
        return product_id

    def order_detail(self, order_type):
        item = order_service.query_user_orders(self.user_id, order_type=order_type)["items"][0]
        return order_service.get_order_detail(self.user_id, item["id"])

    def snapshot(self, product_type, product_id, **fields):
        return seal_booking_snapshot({
            "source": "meituan",
            "is_simulated": True,
            "user_id": self.user_id,
            "product_type": product_type,
            "product_id": product_id,
            "service_start_at": "2040-05-20T08:00:00+08:00",
            "service_end_at": "2040-05-20T10:00:00+08:00",
            "unit_price": "125.50",
            "total_amount": "251.00",
            "passengers": ["赵一", "钱二"],
            **fields,
        })

    def test_train_order_can_be_listed_changed_and_cancelled(self):
        train_id = self.create_product("train")
        other_train_id = self.create_product("train")
        order_service.create_train_order(train_id, self.passenger_id, passengers=["赵一", "钱二"])
        order = self.order_detail("train")
        self.assertEqual(order["detail"]["passengers"], ["赵一", "钱二"])
        self.assertEqual(order["detail"]["ticket_status"], "pending")
        self.assertEqual(order["total_amount"], 1800)
        order_service.update_train_order(order["id"], self.passenger_id, other_train_id)
        updated_order = self.order_detail("train")
        self.assertEqual(updated_order["detail"]["train_product_id"], other_train_id)
        self.assertEqual(updated_order["detail"]["passengers"], ["赵一", "钱二"])
        order_service.cancel_order(order["id"], self.passenger_id)
        self.assertEqual(self.order_detail("train")["detail"]["ticket_status"], "cancelled")

    def test_flight_request_key_cannot_be_reused_with_different_passengers(self):
        flight_id = self.create_product("flight")
        order_service.create_flight_order(flight_id, self.passenger_id, "same-key", passengers=["赵一", "钱二"])
        with self.assertRaises(ValueError):
            order_service.create_flight_order(flight_id, self.passenger_id, "same-key", passengers=["赵一", "孙三"])
        order = self.order_detail("flight")
        self.assertEqual(order["detail"]["passengers"], ["赵一", "钱二"])
        self.assertEqual(order["total_amount"], 1800)

    def test_meituan_product_requires_snapshot(self):
        flight_id = self.create_product("flight", meituan=True)
        with self.assertRaises(ValueError):
            order_service.create_flight_order(flight_id, self.passenger_id)
        self.assertEqual(order_service.query_user_orders(self.user_id)["total"], 0)

    def test_approved_flight_price_and_passengers_remain_frozen(self):
        flight_id = self.create_product("flight", meituan=True)
        snapshot = self.snapshot("flight", flight_id, cabin_class="经济舱",
                                 expires_at="2000-01-01T00:00:00+00:00")
        with get_connection() as conn:
            conn.execute("UPDATE products SET price = 0 WHERE id = %s", (flight_id,))
        order_service.create_flight_order(flight_id, self.passenger_id, "approval", booking_snapshot=snapshot)
        result = order_service.create_flight_order(flight_id, self.passenger_id, "approval", booking_snapshot=snapshot)
        self.assertIn("订单已存在", result)
        self.assertEqual(order_service.query_user_orders(self.user_id)["total"], 1)
        order = self.order_detail("flight")
        self.assertEqual(order["total_amount"], 251)
        self.assertEqual(order["booking_snapshot"], snapshot)
        self.assertEqual(order["detail"]["unit_price"], 125.5)
        self.assertEqual(order["detail"]["cabin_class"], "经济舱")
        self.assertEqual(order["detail"]["passengers"], ["赵一", "钱二"])
        with self.assertRaises(ValueError):
            order_service.create_flight_order(flight_id, self.passenger_id, "approval",
                                              passengers=["赵一", "孙三"], booking_snapshot=snapshot)
        altered = {**snapshot, "total_amount": "200.00"}
        with self.assertRaises(ValueError):
            order_service.create_flight_order(flight_id, self.passenger_id, booking_snapshot=altered)

    def test_signed_flight_amount_must_fit_cents_and_match_passenger_count(self):
        flight_id = self.create_product("flight", meituan=True)
        for fields in (
            {"total_amount": "251.005"},
            {"unit_price": "125.505", "total_amount": "251.01"},
            {"total_amount": "200.00"},
            {"unit_price": "10000000000.00", "total_amount": "20000000000.00"},
        ):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, '金额'):
                order_service.create_flight_order(flight_id, self.passenger_id,
                                                  booking_snapshot=self.snapshot("flight", flight_id, **fields))
        self.assertEqual(order_service.query_user_orders(self.user_id)["total"], 0)

    def test_original_request_replays_after_reschedule_and_product_disable(self):
        train_id = self.create_product("train", meituan=True)
        changed_train_id = self.create_product("train")
        snapshot = self.snapshot("train", train_id, seat_type="二等座")
        order_service.create_train_order(train_id, self.passenger_id, "approval", booking_snapshot=snapshot)
        order = self.order_detail("train")
        order_service.update_train_order(order["id"], self.passenger_id, changed_train_id, passengers=["李四"])
        with get_connection() as conn:
            conn.execute("UPDATE products SET active = false WHERE id = %s", (train_id,))
        replay = order_service.create_train_order(train_id, self.passenger_id, "approval", booking_snapshot=snapshot)
        self.assertIn(order["order_no"], replay)
        self.assertEqual(self.order_detail("train")["detail"]["train_product_id"], changed_train_id)
        with self.assertRaisesRegex(ValueError, '同一请求标识'):
            order_service.create_train_order(train_id, self.passenger_id, "approval",
                                             booking_snapshot=self.snapshot("train", train_id, seat_type="一等座"))
        with self.assertRaisesRegex(ValueError, '同一请求标识'):
            order_service.create_train_order(train_id, self.passenger_id, "approval",
                                             passengers=["王五"], booking_snapshot=snapshot)
        self.assertEqual(order_service.query_user_orders(self.user_id)["total"], 1)

    def test_flight_descriptions_are_frozen_after_catalog_edit(self):
        flight_id = self.create_product("flight", meituan=True)
        snapshot = self.snapshot("flight", flight_id, flight_no="CZ1234", departure_airport="SZX",
                                 arrival_airport="PEK", cabin_class="经济舱")
        with get_connection() as conn:
            conn.execute("""UPDATE flight_products SET flight_no = 'CA9999', departure_airport = 'CAN',
                            arrival_airport = 'PKX' WHERE product_id = %s""", (flight_id,))
        order_service.create_flight_order(flight_id, self.passenger_id, booking_snapshot=snapshot)
        detail = self.order_detail("flight")["detail"]
        self.assertEqual((detail["flight_no"], detail["departure_airport"], detail["arrival_airport"], detail["cabin_class"]),
                         ("CZ1234", "SZX", "PEK", "经济舱"))

    def test_hotel_stay_amount_validates_exact_total_with_rounded_nightly_average(self):
        hotel_id = self.create_product("hotel", meituan=True)
        fields = {
            "room_count": 2, "adult_count": 3, "child_count": 0, "guest_names": ["赵一", "钱二"],
            "hotel_name": "审批酒店", "room_type": "审批房型",
            "checkin_date": "2040-05-20", "checkout_date": "2040-05-23",
            "service_start_at": "2040-05-20T00:00:00+08:00", "service_end_at": "2040-05-23T00:00:00+08:00",
            "unit_price": "33.33", "total_amount": "200.00", "room_stay_amount": "100.00",
            "price_basis": "per_room_stay",
        }
        with self.assertRaisesRegex(ValueError, '金额'):
            night_fields = {**fields, "price_basis": "per_room_night"}
            order_service.create_hotel_order(hotel_id, self.passenger_id,
                                             booking_snapshot=self.snapshot("hotel", hotel_id, **night_fields))
        snapshot = self.snapshot("hotel", hotel_id, **fields)
        order_service.create_hotel_order(hotel_id, self.passenger_id, idempotency_key="stay", booking_snapshot=snapshot)
        result = order_service.create_hotel_order(hotel_id, self.passenger_id, idempotency_key="stay",
                                                 booking_snapshot=snapshot)
        self.assertIn("订单已存在", result)
        order = self.order_detail("hotel")
        self.assertEqual(order["total_amount"], 200)
        self.assertEqual((order["detail"]["hotel_name"], order["detail"]["room_type"]), ("审批酒店", "审批房型"))
        with self.assertRaisesRegex(ValueError, '同一请求标识'):
            order_service.create_hotel_order(hotel_id, self.passenger_id, idempotency_key="stay",
                                             room_count=3, booking_snapshot=snapshot)

    def test_legacy_replay_normalizes_historical_passenger_names(self):
        flight_id = self.create_product("flight")
        order_service.create_flight_order(flight_id, self.passenger_id, "original")
        order = self.order_detail("flight")
        with get_connection() as conn:
            fields = conn.execute("""SELECT column_name FROM information_schema.columns
                                     WHERE table_schema = 'travel' AND table_name = 'orders'""").fetchall()
            if ("creation_request",) in fields:
                conn.execute("UPDATE orders SET creation_request = NULL WHERE id = %s", (order["id"],))
            conn.execute("UPDATE flight_orders SET passengers = %s WHERE order_id = %s",
                         (Jsonb([f" {self.suffix} "]), order["id"]))
        result = order_service.create_flight_order(flight_id, self.passenger_id, "original")
        self.assertIn(order["order_no"], result)

    def test_meituan_hotel_orders_can_overlap_and_use_approved_room_counts(self):
        hotel_id = self.create_product("hotel", meituan=True)
        snapshot = self.snapshot(
            "hotel", hotel_id, room_count=2, adult_count=3, child_count=1,
            guest_names=["赵一", "钱二"], checkin_date="2040-05-20", checkout_date="2040-05-22",
            service_start_at="2040-05-20T00:00:00+08:00", service_end_at="2040-05-22T00:00:00+08:00",
            total_amount="502.00",
        )
        for key in ("first", "second"):
            order_service.create_hotel_order(hotel_id, self.passenger_id, idempotency_key=key,
                                             booking_snapshot=snapshot)
        self.assertEqual(order_service.query_user_orders(self.user_id)["total"], 2)
        order = self.order_detail("hotel")
        self.assertEqual(order["total_amount"], 502)
        self.assertEqual(order["detail"]["guest_names"], ["赵一", "钱二"])
        self.assertEqual(order["detail"]["room_count"], 2)
        self.assertEqual(order["detail"]["adult_count"], 3)
        self.assertEqual(order["detail"]["child_count"], 1)
        self.assertEqual(datetime.fromisoformat(order["service_start_at"]),
                         datetime.fromisoformat(snapshot["service_start_at"]))
        amended = self.snapshot(
            "hotel", hotel_id, room_count=1, adult_count=2, child_count=0, guest_names=["赵一"],
            checkin_date="2040-05-21", checkout_date="2040-05-22",
            service_start_at="2040-05-21T00:00:00+08:00", service_end_at="2040-05-22T00:00:00+08:00",
            unit_price="150.00", total_amount="150.00",
        )
        with self.assertRaises(ValueError):
            order_service.update_hotel_order(order["id"], self.passenger_id, "2040-05-21", "2040-05-22")
        order_service.update_hotel_order(order["id"], self.passenger_id, "2040-05-21", "2040-05-22",
                                         booking_snapshot=amended)
        updated = self.order_detail("hotel")
        self.assertEqual(updated["booking_snapshot"], amended)
        self.assertEqual(updated["total_amount"], 150)
        self.assertEqual(updated["detail"]["room_count"], 1)
        self.assertEqual(updated["detail"]["guest_names"], ["赵一"])

    def test_local_hotel_remains_exclusive_and_update_keeps_guest_details(self):
        hotel_id = self.create_product("hotel")
        order_service.create_hotel_order(
            hotel_id, self.passenger_id, "2040-05-20", "2040-05-22",
            room_count=2, adult_count=3, child_count=1, guest_names=["赵一", "钱二"],
        )
        order = self.order_detail("hotel")
        with self.assertRaises(ValueError):
            order_service.create_hotel_order(hotel_id, self.passenger_id, "2040-05-21", "2040-05-23")
        order_service.update_hotel_order(order["id"], self.passenger_id, "2040-05-23", "2040-05-26")
        updated = self.order_detail("hotel")
        self.assertEqual(updated["total_amount"], 5400)
        self.assertEqual(updated["detail"]["room_count"], 2)
        self.assertEqual(updated["detail"]["adult_count"], 3)
        self.assertEqual(updated["detail"]["child_count"], 1)
        self.assertEqual(updated["detail"]["guest_names"], ["赵一", "钱二"])

    def test_migration_can_be_repeated_and_backfills_legacy_orders(self):
        flight_id = self.create_product("flight")
        order_service.create_flight_order(flight_id, self.passenger_id)
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / "003_meituan_travel.sql"
        migration_sql = migration_path.read_text(encoding="utf-8")
        with get_connection() as conn:
            conn.execute("ALTER TABLE flight_orders DROP COLUMN passengers, DROP COLUMN cabin_class, DROP COLUMN unit_price")
            conn.execute("ALTER TABLE orders DROP COLUMN booking_snapshot")
            conn.execute("ALTER TABLE orders DROP COLUMN IF EXISTS creation_request")
            conn.execute("DROP TABLE train_orders, train_products")
            conn.execute(migration_sql, prepare=False)
            conn.execute(migration_sql, prepare=False)
            detail = conn.execute(
                "SELECT passengers, unit_price FROM flight_orders WHERE flight_product_id = %s", (flight_id,),
            ).fetchone()
            self.assertEqual(detail, ([self.suffix], 900))
            conn.rollback()

    def test_application_startup_upgrades_legacy_schema_for_train_booking(self):
        from backend.app.admin.storage import initialize_schema
        from backend.app.services.travel_products import materialize_product

        flight_id = self.create_product("flight")
        order_service.create_flight_order(flight_id, self.passenger_id)
        with get_connection() as conn, conn.transaction(force_rollback=True):
            # 模拟已建表但尚未执行美团迁移的旧库，测试结束回滚全部结构变更。
            conn.execute("""ALTER TABLE products DROP CONSTRAINT products_product_type_check,
                ADD CONSTRAINT products_product_type_check
                CHECK (product_type IN ('flight', 'hotel', 'car')) NOT VALID""")
            conn.execute("""ALTER TABLE orders DROP CONSTRAINT orders_order_type_check,
                ADD CONSTRAINT orders_order_type_check
                CHECK (order_type IN ('flight', 'hotel', 'car')) NOT VALID,
                DROP COLUMN booking_snapshot, DROP COLUMN creation_request""")
            conn.execute("ALTER TABLE flight_orders DROP COLUMN passengers, DROP COLUMN cabin_class, DROP COLUMN unit_price")

            @contextmanager
            def borrowed_connection():
                yield conn

            with patch("backend.app.admin.storage.get_connection", borrowed_connection), patch(
                    "backend.app.services.travel_products.get_connection", borrowed_connection), patch.object(
                    order_service, "get_connection", borrowed_connection):
                initialize_schema()
                initialize_schema()
                candidate = {
                    "product_type": "train", "bookable": True, "title": "测试高铁",
                    "price": "125.50", "source_url": "https://dpurl.cn/train",
                    "details": {"train_no": "G" + self.suffix, "train_type": "高铁",
                        "departure_station": "长沙南", "arrival_station": "深圳北", "seat_type": "二等座",
                        "scheduled_departure": "2040-05-20T08:00:00+08:00",
                        "scheduled_arrival": "2040-05-20T10:00:00+08:00"},
                }
                train_id = materialize_product(candidate)
                order_service.create_train_order(train_id, self.passenger_id,
                    booking_snapshot=self.snapshot("train", train_id, seat_type="二等座"))
                order = conn.execute("""SELECT detail.train_product_id,detail.passengers,
                    booking.total_amount,booking.booking_snapshot FROM orders booking
                    JOIN train_orders detail ON detail.order_id=booking.id WHERE booking.user_id=%s""",
                    (self.user_id,)).fetchone()
                self.assertEqual(order[:3], (train_id, ["赵一", "钱二"], 251))
                self.assertTrue(order[3]["is_simulated"])
                legacy = conn.execute("SELECT passengers,unit_price FROM flight_orders WHERE flight_product_id=%s",
                                      (flight_id,)).fetchone()
                self.assertEqual(legacy, ([self.suffix], 900))
