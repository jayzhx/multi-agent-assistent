"""管理员直接维护订单的权限、原表单、金额和审计回归。"""

import unittest
import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from backend.app.api.main import app
from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection
from backend.app.services import order_service
from backend.app.services.travel_quotes import seal_booking_snapshot, validate_booking_snapshot


class AdminOrderTests(unittest.TestCase):
    def setUp(self):
        with get_connection() as conn:
            if not conn.execute("SELECT current_database()").fetchone()[0].startswith("travel_test_"):
                self.skipTest("请在隔离测试库运行。")
        self.suffix = uuid.uuid4().hex[:10]
        self.actor = create_user(f"order-admin-{self.suffix}", "test-password")
        self.owner = create_user(f"order-owner-{self.suffix}", "test-password")
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles=1 WHERE id=%s", (self.actor["id"],))
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.actor["id"]))
        self.products = []
        self.start = date.today() + timedelta(days=10)
        self.end = self.start + timedelta(days=2)

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM operation_log WHERE actor_id=%s", (self.actor["id"],))
            conn.execute("DELETE FROM orders WHERE user_id=%s", (self.owner["id"],))
            conn.execute("DELETE FROM products WHERE id=ANY(%s)", (self.products,))
            conn.execute("DELETE FROM user_sessions WHERE user_id=ANY(%s)", ([self.owner["id"], self.actor["id"]],))
            conn.execute("DELETE FROM users WHERE id=ANY(%s)", ([self.owner["id"], self.actor["id"]],))

    def create_order(self, kind="hotel"):
        with get_connection() as conn:
            product_id = conn.execute("""INSERT INTO products(product_code,product_type,name,price)
                VALUES (%s,%s,'管理测试产品',100) RETURNING id""",
                (f"ADMIN-{uuid.uuid4().hex}".upper(), kind)).fetchone()[0]
            self.products.append(product_id)
            if kind == "hotel":
                conn.execute("INSERT INTO hotel_products(product_id,location,room_type) VALUES (%s,'上海','标准间')", (product_id,))
            elif kind == "car":
                conn.execute("INSERT INTO car_products(product_id,location,vehicle_class) VALUES (%s,'上海','轿车')", (product_id,))
            elif kind == "flight":
                conn.execute("""INSERT INTO flight_products(product_id,flight_no,departure_airport,arrival_airport,
                    scheduled_departure,scheduled_arrival) VALUES (%s,%s,'SHA','PEK',%s::date,%s::date + interval '2 hour')""",
                    (product_id, self.suffix, self.start, self.start))
            else:
                conn.execute("""INSERT INTO train_products(product_id,train_no,departure_station,arrival_station,
                    scheduled_departure,scheduled_arrival,seat_type) VALUES (%s,%s,'上海虹桥','杭州东',%s::date,
                    %s::date + interval '1 hour','二等座')""", (product_id, self.suffix, self.start, self.start))
        passenger_id = f"user-{self.owner['id']}"
        if kind == "hotel":
            order_service.create_hotel_order(product_id, passenger_id, self.start, self.end, guest_names=["张三"])
        elif kind == "car":
            order_service.create_car_order(product_id, passenger_id, self.start, self.end)
        else:
            getattr(order_service, f"create_{kind}_order")(product_id, passenger_id, passengers=["张三"])
        with get_connection() as conn:
            return conn.execute("SELECT id FROM orders WHERE user_id=%s ORDER BY id DESC LIMIT 1", (self.owner["id"],)).fetchone()[0]

    def detail(self, order_id):
        return order_service.get_order_detail(self.owner["id"], order_id)

    def test_hotel_edits_original_fields_immediately_and_audits_actual_actor(self):
        order_id = self.create_order()
        response = self.client.put(f"/admin/orders/{order_id}", json={
            "start_date": self.start.isoformat(), "end_date": (self.end + timedelta(days=1)).isoformat(),
            "room_count": 2, "adult_count": 2, "child_count": 1, "guest_names": [" 李四 ", "王五"], "special_requests": "安静房间",
        })
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["user_id"], self.owner["id"])
        self.assertEqual(item["detail"]["guest_names"], ["李四", "王五"])
        self.assertEqual(item["detail"]["special_requests"], "安静房间")
        self.assertEqual(item["total_amount"], 600)
        self.assertEqual(item["detail"]["total_amount"], 600)
        self.assertEqual(response.json()["item"]["total_amount"], 600)
        with get_connection(rows_as_dict=True) as conn:
            self.assertEqual(conn.execute("SELECT count(*) AS n FROM pending_actions").fetchone()["n"], 0)
            event = conn.execute("SELECT actor_id,details FROM operation_log WHERE target_id=%s AND action='update_order'", (str(order_id),)).fetchone()
        self.assertEqual(event["actor_id"], self.actor["id"])
        self.assertEqual(event["details"]["before_data"]["detail"]["guest_names"], ["张三"])
        self.assertEqual(event["details"]["after_data"]["detail"]["guest_names"], ["李四", "王五"])

    def test_train_edits_names_and_phones_without_requiring_new_product_or_approval(self):
        order_id = self.create_order("train")
        before = self.detail(order_id)
        snapshot = seal_booking_snapshot({"source": "meituan", "is_simulated": True, "user_id": self.owner["id"],
            "product_type": "train", "product_id": self.products[-1], "passengers": ["张三"],
            "passenger_phones": ["13800138000"], "unit_price": "100.00", "total_amount": "100.00",
            "service_start_at": before["service_start_at"], "service_end_at": before["service_end_at"]})
        with get_connection() as conn:
            conn.execute("UPDATE orders SET booking_snapshot=%s WHERE id=%s", (Jsonb(snapshot), order_id))
        response = self.client.put(f"/admin/orders/{order_id}", json={
            "passengers": ["李四", "王五"], "passenger_phones": ["13800138001", "13800138002"]})
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["detail"]["passengers"], ["李四", "王五"])
        self.assertEqual(item["detail"]["train_product_id"], self.products[-1])
        self.assertEqual(item["detail"]["ticket_status"], before["detail"]["ticket_status"])
        self.assertEqual(item["total_amount"], 200)
        self.assertEqual(item["detail"]["total_amount"], 200)
        self.assertEqual(item["booking_snapshot"]["passenger_phones"], ["13800138001", "13800138002"])
        validate_booking_snapshot(item["booking_snapshot"], user_id=self.owner["id"], product_type="train", product_id=self.products[-1])

    def test_flight_edits_passenger_in_place_and_preserves_schedule(self):
        order_id = self.create_order("flight")
        before = self.detail(order_id)
        response = self.client.put(f"/admin/orders/{order_id}", json={"passengers": ["李四"], "passenger_phone": "13800138001"})
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["detail"]["passenger_name"], "李四")
        self.assertEqual(item["detail"]["passenger_phone"], "13800138001")
        self.assertEqual(item["service_start_at"], before["service_start_at"])

    def test_transport_amount_retains_exact_cents_in_signed_snapshot(self):
        order_id = self.create_order("train")
        before = self.detail(order_id)
        snapshot = seal_booking_snapshot({"source": "meituan", "is_simulated": True, "user_id": self.owner["id"],
            "product_type": "train", "product_id": self.products[-1], "passengers": ["张三"],
            "unit_price": "0.10", "total_amount": "0.10", "service_start_at": before["service_start_at"],
            "service_end_at": before["service_end_at"]})
        with get_connection() as conn:
            conn.execute("UPDATE train_orders SET unit_price=0.10,total_amount=0.10 WHERE order_id=%s", (order_id,))
            conn.execute("UPDATE orders SET total_amount=0.10,booking_snapshot=%s WHERE id=%s", (Jsonb(snapshot), order_id))
        response = self.client.put(f"/admin/orders/{order_id}", json={"passengers": ["张三", "李四", "王五"],
            "passenger_phones": ["13800138000", "13800138001", "13800138002"]})
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["total_amount"], 0.3)
        self.assertEqual(item["booking_snapshot"]["total_amount"], "0.30")
        validate_booking_snapshot(item["booking_snapshot"], user_id=self.owner["id"], product_type="train", product_id=self.products[-1])

    def test_local_hotel_date_conflict_does_not_overwrite_original_booking(self):
        order_id = self.create_order()
        order_service.create_hotel_order(self.products[-1], f"user-{self.owner['id']}",
            self.end + timedelta(days=1), self.end + timedelta(days=3), guest_names=["李四"])
        before = self.detail(order_id)
        response = self.client.put(f"/admin/orders/{order_id}", json={"end_date": (self.end + timedelta(days=2)).isoformat()})
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.detail(order_id), before)

    def test_train_phone_validation_does_not_discard_names_or_contacts(self):
        order_id = self.create_order("train")
        before = self.detail(order_id)
        for payload in ({"passengers": ["张三", "李四"], "passenger_phones": ["13800138000"]},
                        {"passenger_phones": ["abc1234"]}):
            response = self.client.put(f"/admin/orders/{order_id}", json=payload)
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(self.detail(order_id), before)

    def test_rolling_hotel_keeps_child_ages_consistent_when_occupancy_changes(self):
        order_id = self.create_order()
        before = self.detail(order_id)
        snapshot = seal_booking_snapshot({"source": "rolling", "is_simulated": True, "user_id": self.owner["id"],
            "product_type": "hotel", "product_id": self.products[-1], "pricing_mode": "average_price_simulation",
            "rolling_hotel_id": "1001", "rolling_rate_plan_id": "2001", "unit_price": "100.00", "total_amount": "200.00",
            "checkin_date": self.start.isoformat(), "checkout_date": self.end.isoformat(), "room_count": 1,
            "adult_count": 1, "child_count": 1, "child_ages": [5], "guest_names": ["张三"],
            "special_requests": "安静无烟房", "service_start_at": before["service_start_at"], "service_end_at": before["service_end_at"]})
        with get_connection() as conn:
            conn.execute("UPDATE hotel_orders SET child_count=1 WHERE order_id=%s", (order_id,))
            conn.execute("UPDATE orders SET booking_snapshot=%s WHERE id=%s", (Jsonb(snapshot), order_id))
        original = self.detail(order_id)
        for payload in ({"child_count": 2}, {"child_count": 2, "child_ages": [5]},
                        {"child_ages": [-1]}, {"child_ages": [18]}, {"child_ages": [True]}):
            with self.subTest(payload=payload):
                response = self.client.put(f"/admin/orders/{order_id}", json=payload)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(self.detail(order_id), original)
        response = self.client.put(f"/admin/orders/{order_id}", json={"child_count": 2, "child_ages": [5, 8], "guest_names": ["李四"]})
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["detail"]["child_count"], 2)
        self.assertEqual(item["booking_snapshot"]["child_ages"], [5, 8])
        self.assertEqual(item["booking_snapshot"]["special_requests"], "安静无烟房")
        validate_booking_snapshot(item["booking_snapshot"], user_id=self.owner["id"], product_type="hotel", product_id=self.products[-1])

    def test_car_edits_driver_and_original_dates(self):
        order_id = self.create_order("car")
        response = self.client.put(f"/admin/orders/{order_id}", json={"driver_name": "李四", "driver_phone": "13800138001",
            "pickup_location": "虹桥站", "return_location": "虹桥站", "start_date": self.start.isoformat(),
            "end_date": (self.end + timedelta(days=1)).isoformat()})
        self.assertEqual(response.status_code, 200, response.text)
        item = self.detail(order_id)
        self.assertEqual(item["detail"]["driver_name"], "李四")
        self.assertEqual(item["detail"]["day_counts"], 3)
        self.assertEqual(item["total_amount"], 300)

    def test_cancel_is_immediate_for_all_active_states_and_idempotent(self):
        order_id = self.create_order("train")
        for status in (1, 2, 3):
            with self.subTest(status=status):
                with get_connection() as conn:
                    conn.execute("UPDATE orders SET status=%s WHERE id=%s", (status, order_id))
                    conn.execute("UPDATE train_orders SET ticket_status='pending' WHERE order_id=%s", (order_id,))
                response = self.client.post(f"/admin/orders/{order_id}/cancel")
                self.assertEqual(response.status_code, 200, response.text)
                item = self.detail(order_id)
                self.assertEqual(item["status"], 4)
                self.assertEqual(item["detail"]["ticket_status"], "cancelled")
                self.assertIsNotNone(item["cancelled_time"])
                self.assertEqual(self.client.post(f"/admin/orders/{order_id}/cancel").status_code, 200)
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM pending_actions").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM operation_log WHERE action='cancel_order' AND target_id=%s", (str(order_id),)).fetchone()[0], 3)

    def test_only_admin_can_modify_or_cancel_and_missing_orders_return_404(self):
        order_id = self.create_order()
        for client, status in ((TestClient(app), 401), (self.client, 403)):
            if client is self.client:
                client.cookies.set("auth_token", create_auth_token(self.owner["id"]))
            self.assertEqual(client.put(f"/admin/orders/{order_id}", json={"guest_names": ["李四"]}).status_code, status)
            self.assertEqual(client.post(f"/admin/orders/{order_id}/cancel").status_code, status)
        self.client.cookies.set("auth_token", create_auth_token(self.actor["id"]))
        self.assertEqual(self.client.put("/admin/orders/9999999999", json={"guest_names": ["李四"]}).status_code, 404)
        self.assertEqual(self.client.post("/admin/orders/9999999999/cancel").status_code, 404)

    def test_invalid_edits_leave_order_unchanged(self):
        order_id = self.create_order()
        before = self.detail(order_id)
        for payload in ({}, {"guest_names": []}, {"guest_names": [" "]}, {"room_count": 0},
                        {"room_count": 1.5}, {"total_amount": 1}, {"user_id": self.actor["id"]},
                        {"passengers": ["李四"]}, {"start_date": self.end.isoformat(), "end_date": self.start.isoformat()}):
            with self.subTest(payload=payload):
                response = self.client.put(f"/admin/orders/{order_id}", json=payload)
                self.assertIn(response.status_code, (400, 422), response.text)
                self.assertEqual(self.detail(order_id), before)

    def test_cancelled_failed_and_issued_orders_cannot_be_edited(self):
        order_id = self.create_order("flight")
        for status in (4, 5):
            with get_connection() as conn:
                conn.execute("UPDATE orders SET status=%s WHERE id=%s", (status, order_id))
            self.assertEqual(self.client.put(f"/admin/orders/{order_id}", json={"passengers": ["李四"]}).status_code, 400)
        with get_connection() as conn:
            conn.execute("UPDATE orders SET status=3 WHERE id=%s", (order_id,))
            conn.execute("UPDATE flight_orders SET ticket_status='issued' WHERE order_id=%s", (order_id,))
        self.assertEqual(self.client.put(f"/admin/orders/{order_id}", json={"passengers": ["李四"]}).status_code, 400)
        self.assertEqual(self.client.post(f"/admin/orders/{order_id}/cancel").status_code, 400)
