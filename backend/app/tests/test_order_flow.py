import asyncio
import json
import unittest
import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient


# 导入图和 API 时屏蔽 Qdrant 健康检查，避免测试依赖向量服务。
with patch("qdrant_client.QdrantClient.get_collections") as get_collections:
    get_collections.return_value = SimpleNamespace(collections=[])
    from backend.app.db.database import get_connection
    from backend.app.services import chat_service
    from backend.app.services.order_service import (
        cancel_order,
        create_car_order,
        create_flight_order,
        create_hotel_order,
        create_trip_order,
        get_order_detail,
        list_user_orders,
        resolve_service_dates,
        update_car_order,
        update_flight_order,
        update_hotel_order,
    )
    from backend.app.core.auth_manager import create_auth_token, create_user
    from backend.app.db.user_data_manager import (
        attach_external_approval,
        set_pending_action,
        sync_session_identity,
    )
    from backend.app.api.main import app
    from backend.app.integrations.feishu.event_service import apply_feishu_status
    from backend.app.integrations.feishu.long_connection import build_event_handler
    from backend.app.agents.tools.cars import cars_vectordb, search_car_rentals
    from backend.app.agents.tools.excursions import search_trip_recommendations
    from backend.app.agents.tools.flights import flights_vectordb, search_flights
    from backend.app.agents.tools.hotels import hotels_vectordb, search_hotels


def tearDownModule():
    from lark_oapi.ws import client as lark_ws_client

    if not lark_ws_client.loop.is_running() and not lark_ws_client.loop.is_closed():
        lark_ws_client.loop.close()


class OrderFlowRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # 集成测试仅允许在隔离测试库创建及清理业务数据。
        with get_connection() as conn:
            database_name = conn.execute("SELECT current_database()").fetchone()[0]
        if not database_name.startswith("travel_test_"):
            self.skipTest("请通过 backend.app.scripts.run_tests 在隔离数据库运行。")
        self.feishu_patch = patch(
            "backend.app.api.main.create_approval_instance",
            new=AsyncMock(return_value=None),
        )
        self.feishu_patch.start()
        self.addCleanup(self.feishu_patch.stop)
        suffix = uuid.uuid4().hex[:10]
        self.product_ids = []
        with get_connection() as conn:
            with conn.cursor() as cursor:
                for product_type, location, price in [
                    ('flight', 'SZX', 599), ('flight', 'PEK', 699),
                    ('hotel', '深圳宝安区', 399), ('hotel', '深圳南山区', 499),
                    ('car', '深圳宝安区', 299), ('car', '深圳南山区', 399),
                ]:
                    cursor.execute("INSERT INTO products (product_code, product_type, name, price) VALUES (%s, %s, %s, %s) RETURNING id",
                                   (f"TEST-{suffix}-{len(self.product_ids)}".upper(), product_type, f"测试{product_type}", price))
                    product_id = cursor.fetchone()[0]
                    self.product_ids.append(product_id)
                    if product_type == 'flight':
                        flight_no = 'CZ3156' if location == 'PEK' else 'CZ1001'
                        arrival = 'SZX' if location == 'PEK' else 'PEK'
                        cursor.execute("""INSERT INTO flight_products (product_id, flight_no, departure_airport,
                            arrival_airport, scheduled_departure, scheduled_arrival)
                            VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP + INTERVAL '10 day', CURRENT_TIMESTAMP + INTERVAL '10 day 3 hour')""",
                            (product_id, flight_no, location, arrival))
                    elif product_type == 'hotel':
                        cursor.execute("INSERT INTO hotel_products (product_id, location, room_type) VALUES (%s, %s, '标准间')", (product_id, location))
                    else:
                        cursor.execute("INSERT INTO car_products (product_id, location, vehicle_class, seat_count) VALUES (%s, %s, '轿车', 5)", (product_id, location))
        self.flight_id, self.other_flight_id, self.hotel_id, self.other_hotel_id, self.car_id, self.other_car_id = self.product_ids
        self.users = [
            create_user(f"order-flow-{suffix}-a", "test-password"),
            create_user(f"order-flow-{suffix}-b", "test-password"),
        ]
        self.pending_action = {
            "tool_calls": [
                {
                    "id": "call-book-flight",
                    "name": "book_flight",
                    "args": {"flight_id": self.flight_id},
                }
            ]
        }

    def tearDown(self):
        user_ids = [user["id"] for user in self.users]
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM orders WHERE user_id = ANY(%s)", (user_ids,))
                cursor.execute("DELETE FROM user_sessions WHERE user_id = ANY(%s)", (user_ids,))
                cursor.execute("DELETE FROM users WHERE id = ANY(%s)", (user_ids,))
                cursor.execute("DELETE FROM products WHERE id = ANY(%s)", (self.product_ids,))

    def build_session(self, user):
        session_id = f"test-order-flow-{user['id']}"
        return {
            "session_id": session_id,
            "config": {
                "thread_id": session_id,
                "passenger_id": user["passenger_id"],
                "user_id": user["id"],
            },
        }

    async def process_decision(self, user, decision):
        with patch.object(chat_service, "approvals_enabled", return_value=True), patch.object(
            chat_service, "claim_pending_action", return_value=self.pending_action
        ), patch.object(chat_service, "add_operation_log"), patch.object(
            chat_service, "resolve_pending_action"
        ):
            return await chat_service.process_user_decision(
                self.build_session(user),
                decision,
            )

    async def test_reject_does_not_create_order(self):
        result = await self.process_decision(self.users[0], "reject")

        self.assertEqual(result, "操作已被用户取消。")
        self.assertEqual(list_user_orders(self.users[0]["id"]), [])

    def test_stale_demo_dates_default_to_future(self):
        today = date.today()
        start_date, end_date = resolve_service_dates(
            None,
            None,
            today - timedelta(days=2),
            today - timedelta(days=1),
        )

        self.assertEqual(start_date, today + timedelta(days=1))
        self.assertEqual(end_date, today + timedelta(days=2))

    async def test_approve_creates_flight_order(self):
        result = await self.process_decision(self.users[0], "approve")
        orders = list_user_orders(self.users[0]["id"])
        self.assertIn("航班订单创建成功", result)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["order_type"], "flight")
        self.assertEqual(orders[0]["status"], 3)
        detail = get_order_detail(self.users[0]["id"], orders[0]["id"])
        self.assertEqual(detail["detail"]["ticket_status"], "pending")
        self.assertEqual(detail["total_amount"], 599)
        self.assertIn("尚未出票", result)

    async def test_repeated_approval_keeps_one_order(self):
        await self.process_decision(self.users[0], "approve")
        result = await self.process_decision(self.users[0], "approve")

        self.assertIn("订单已存在", result)
        self.assertEqual(len(list_user_orders(self.users[0]["id"])), 1)

    async def test_orders_endpoint_only_returns_current_user_orders(self):
        create_flight_order(self.flight_id, self.users[0]["passenger_id"])
        create_flight_order(self.other_flight_id, self.users[1]["passenger_id"])

        with TestClient(app) as client:
            client.cookies.set("auth_token", create_auth_token(self.users[0]["id"]))
            response = client.get("/orders")

        self.assertEqual(response.status_code, 200)
        orders = response.json()["orders"]
        self.assertEqual(len(orders), 1)
        self.assertEqual(
            orders[0]["order_no"],
            list_user_orders(self.users[0]["id"])[0]["order_no"],
        )

    async def test_session_api_creates_switches_and_checks_ownership(self):
        own_session = self.build_session(self.users[0])
        other_session = self.build_session(self.users[1])
        sync_session_identity(own_session["session_id"], self.users[0], own_session["config"])
        sync_session_identity(other_session["session_id"], self.users[1], other_session["config"])

        with TestClient(app) as client:
            client.cookies.set("auth_token", create_auth_token(self.users[0]["id"]))
            client.cookies.set("session_id", own_session["session_id"])
            create_response = client.post("/sessions")
            created_session_id = create_response.json()["session_id"]
            list_response = client.get("/sessions")
            activate_response = client.post(f"/sessions/{own_session['session_id']}/activate")
            forbidden_response = client.post(f"/sessions/{other_session['session_id']}/activate")

        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(list_response.json()["active_session_id"], created_session_id)
        self.assertIn(
            created_session_id,
            {item["session_id"] for item in list_response.json()["sessions"]},
        )
        self.assertEqual(activate_response.status_code, 200)
        self.assertEqual(forbidden_response.status_code, 404)

    async def approve_tool(self, tool_name, args):
        self.pending_action = {
            "tool_calls": [{
                "id": f"call-{tool_name}",
                "name": tool_name,
                "args": args,
            }]
        }
        return await self.process_decision(self.users[0], "approve")

    async def test_approve_creates_hotel_order(self):
        result = await self.approve_tool("book_hotel", {"hotel_id": self.hotel_id})
        order = list_user_orders(self.users[0]["id"])[0]

        self.assertIn("酒店订单创建成功", result)
        self.assertEqual(order["order_type"], "hotel")
        self.assertIsNotNone(get_order_detail(self.users[0]["id"], order["id"])["detail"])

    async def test_feishu_long_connection_approval_creates_hotel_order(self):
        session_data = self.build_session(self.users[0])
        sync_session_identity(
            session_data["session_id"],
            self.users[0],
            session_data["config"],
        )
        action_id = set_pending_action(
            session_data["session_id"],
            {
                "tool_calls": [{
                    "id": "call-feishu-book-hotel",
                    "name": "book_hotel",
                    "args": {"hotel_id": self.hotel_id},
                }],
            },
        )
        attach_external_approval(
            action_id,
            provider="feishu",
            instance_code="feishu-instance-hotel",
            external_status="PENDING",
        )
        event_handler = build_event_handler(apply_feishu_status)
        payload = json.dumps({
            "uuid": "event-hotel-approved",
            "event": {
                "type": "approval_instance",
                "instance_code": "feishu-instance-hotel",
                "status": "APPROVED",
            },
        }).encode("utf-8")

        approval_state = None
        with patch.object(chat_service, "approvals_enabled", return_value=True):
            event_handler._do_without_validation(payload)
            for _ in range(30):
                with get_connection() as conn:
                    with conn.cursor() as cursor:
                        cursor.execute(
                            "SELECT status, external_status FROM pending_actions WHERE id = %s",
                            (action_id,),
                        )
                        approval_state = cursor.fetchone()
                if list_user_orders(self.users[0]["id"]) and approval_state[0] == "approved":
                    break
                await asyncio.sleep(0.1)

        orders = list_user_orders(self.users[0]["id"])

        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["order_type"], "hotel")
        self.assertEqual(orders[0]["status"], 3)
        self.assertEqual(approval_state, ("approved", "APPROVED"))

    async def test_approve_creates_car_order(self):
        result = await self.approve_tool("book_car_rental", {"rental_id": self.car_id})
        order = list_user_orders(self.users[0]["id"])[0]

        self.assertIn("租车订单创建成功", result)
        self.assertEqual(order["order_type"], "car")
        self.assertIsNotNone(get_order_detail(self.users[0]["id"], order["id"])["detail"])

    async def test_trip_booking_is_not_supported(self):
        with self.assertRaisesRegex(ValueError, "暂不支持"):
            create_trip_order(1, self.users[0]["passenger_id"])
        self.assertEqual(search_trip_recommendations.invoke({"query": "行程"}), [])
        self.assertEqual(list_user_orders(self.users[0]["id"]), [])

    async def test_booked_inventory_rejects_another_user(self):
        first_passenger = self.users[0]["passenger_id"]
        second_passenger = self.users[1]["passenger_id"]

        create_hotel_order(self.hotel_id, first_passenger)
        with self.assertRaisesRegex(ValueError, "酒店产品已被预订"):
            create_hotel_order(self.hotel_id, second_passenger)

        create_car_order(self.car_id, first_passenger)
        with self.assertRaisesRegex(ValueError, "租车产品已被预订"):
            create_car_order(self.car_id, second_passenger)

        self.assertEqual(list_user_orders(self.users[1]["id"]), [])

    async def test_cancel_updates_order_and_cancelled_time(self):
        create_hotel_order(self.hotel_id, self.users[0]["passenger_id"])
        order = list_user_orders(self.users[0]["id"])[0]

        result = cancel_order(order["id"], self.users[0]["passenger_id"])
        detail = get_order_detail(self.users[0]["id"], order["id"])

        self.assertIn("已成功取消", result)
        self.assertEqual(detail["status"], 4)
        self.assertIsNotNone(detail["cancelled_time"])

    async def test_update_all_order_types_changes_formal_order(self):
        passenger_id = self.users[0]["passenger_id"]
        start_date = date.today() + timedelta(days=10)
        end_date = start_date + timedelta(days=3)

        create_hotel_order(self.hotel_id, passenger_id)
        hotel_order = list_user_orders(self.users[0]["id"])[0]
        update_hotel_order(hotel_order["id"], passenger_id, start_date, end_date)
        self.assertEqual(
            get_order_detail(self.users[0]["id"], hotel_order["id"])["detail"]["checkin_date"],
            start_date.isoformat(),
        )

        create_car_order(self.car_id, passenger_id)
        car_order = next(order for order in list_user_orders(self.users[0]["id"]) if order["order_type"] == "car")
        update_car_order(car_order["id"], passenger_id, start_date, end_date)
        self.assertEqual(
            get_order_detail(self.users[0]["id"], car_order["id"])["total_amount"],
            299 * 3,
        )

        create_flight_order(self.flight_id, passenger_id)
        flight_order = next(order for order in list_user_orders(self.users[0]["id"]) if order["order_type"] == "flight")
        update_flight_order(flight_order["id"], passenger_id, self.other_flight_id)
        self.assertEqual(
            get_order_detail(self.users[0]["id"], flight_order["id"])["detail"]["flight_no"],
            "CZ3156",
        )

    async def test_order_detail_and_cancel_request_api_flow(self):
        create_hotel_order(self.hotel_id, self.users[0]["passenger_id"])
        order = list_user_orders(self.users[0]["id"])[0]

        with TestClient(app) as client:
            client.cookies.set("auth_token", create_auth_token(self.users[0]["id"]))
            detail_response = client.get(f"/orders/{order['id']}")
            request_response = client.post(f"/orders/{order['id']}/cancel-request")
            pending_response = client.get("/pending-action")
            approval_response = client.post("/approve-action")
            cancelled_response = client.get(f"/orders/{order['id']}")

        self.assertEqual(detail_response.status_code, 200)
        self.assertTrue(detail_response.json()["order"]["detail"]["hotel_name"])
        self.assertEqual(request_response.status_code, 200)
        self.assertEqual(
            pending_response.json()["pending_action"]["tool_calls"][0]["name"],
            "cancel_hotel",
        )
        self.assertIn(
            "审批事项：取消酒店订单",
            pending_response.json()["pending_action"]["approval_summary"],
        )
        self.assertIn(
            order["order_no"],
            pending_response.json()["pending_action"]["approval_summary"],
        )
        approval_detail = pending_response.json()["pending_action"]["approval_details"][0]
        self.assertEqual(approval_detail["action_type"], "cancel_hotel")
        self.assertEqual(approval_detail["title"], "取消酒店订单")
        self.assertIn(
            {"label": "订单号", "value": order["order_no"]},
            approval_detail["fields"],
        )
        self.assertIn("已成功取消", approval_response.json()["response"])
        self.assertEqual(cancelled_response.json()["order"]["status"], 4)

    async def test_vector_search_uses_postgresql_dynamic_status(self):
        passenger_id = self.users[0]["passenger_id"]
        start_date = date.today() + timedelta(days=30)
        create_hotel_order(self.hotel_id, passenger_id, start_date, start_date + timedelta(days=1))
        create_car_order(self.car_id, passenger_id, start_date, start_date + timedelta(days=1))

        stale_payloads = {
            "hotel": {"product_id": self.hotel_id, "content": "酒店固定介绍", "booked": False},
            "car": {"product_id": self.car_id, "content": "车辆固定介绍", "booked": False},
        }
        with patch.object(
            hotels_vectordb,
            "search",
            return_value=[SimpleNamespace(payload=stale_payloads["hotel"], score=0.9)],
        ), patch.object(
            cars_vectordb,
            "search",
            return_value=[SimpleNamespace(payload=stale_payloads["car"], score=0.9)],
        ):
            hotel = search_hotels.invoke({"query": "深圳酒店", "limit": 1})[0]
            car = search_car_rentals.invoke({"query": "深圳租车", "limit": 1})[0]

        self.assertTrue(hotel["booked"])
        self.assertTrue(car["booked"])

    async def test_location_filters_exclude_other_districts(self):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT product_id FROM hotel_products WHERE location ILIKE %s LIMIT 1",
                    ("%宝安%",),
                )
                matching_hotel_id = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT product_id FROM hotel_products WHERE location NOT ILIKE %s LIMIT 1",
                    ("%宝安%",),
                )
                other_hotel_id = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT product_id FROM car_products WHERE location ILIKE %s LIMIT 1",
                    ("%宝安%",),
                )
                matching_car_id = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT product_id FROM car_products WHERE location NOT ILIKE %s LIMIT 1",
                    ("%宝安%",),
                )
                other_car_id = cursor.fetchone()[0]

        with patch.object(
            hotels_vectordb,
            "search",
            return_value=[
                SimpleNamespace(payload={"product_id": other_hotel_id, "content": "其他区酒店"}, score=0.95),
                SimpleNamespace(payload={"product_id": matching_hotel_id, "content": "宝安区酒店"}, score=0.9),
            ],
        ), patch.object(
            cars_vectordb,
            "search",
            return_value=[
                SimpleNamespace(payload={"product_id": other_car_id, "content": "其他区租车"}, score=0.95),
                SimpleNamespace(payload={"product_id": matching_car_id, "content": "宝安区租车"}, score=0.9),
            ],
        ):
            hotels = search_hotels.invoke({"query": "宝安住宿", "location": "深圳市宝安区", "limit": 5})
            cars = search_car_rentals.invoke({"query": "宝安租车", "location": "宝安区", "limit": 5})

        self.assertEqual([item["id"] for item in hotels], [matching_hotel_id])
        self.assertEqual([item["id"] for item in cars], [matching_car_id])

    async def test_flight_departure_alias_is_a_strict_filter(self):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT product_id FROM flight_products WHERE departure_airport = 'SZX' LIMIT 1")
                shenzhen_flight_id = cursor.fetchone()[0]
                cursor.execute("SELECT product_id FROM flight_products WHERE departure_airport <> 'SZX' LIMIT 1")
                other_flight_id = cursor.fetchone()[0]

        with patch.object(
            flights_vectordb,
            "search",
            return_value=[
                SimpleNamespace(payload={"product_id": other_flight_id, "content": "其他城市出发"}, score=0.95),
                SimpleNamespace(payload={"product_id": shenzhen_flight_id, "content": "深圳出发"}, score=0.9),
            ],
        ):
            flights = search_flights.invoke({
                "query": "深圳出发的航班",
                "departure": "深圳宝安机场",
                "limit": 5,
            })

        self.assertEqual([item["flight_id"] for item in flights], [shenzhen_flight_id])
        self.assertTrue(all(item["departure_airport"] == "SZX" for item in flights))

    async def test_vector_index_reads_current_catalog_columns(self):
        from backend.app.rag.vectordb.vectordb import VectorDB

        for table_name, collection_name in [
            ("flight_products", "flights_collection"),
            ("hotel_products", "hotels_collection"),
            ("car_products", "car_rentals_collection"),
        ]:
            vector = object.__new__(VectorDB)
            vector.table_name = table_name
            vector.collection_name = collection_name
            vector.client = Mock()
            # 只验证数据库读取和文档生成，不请求向量服务或写入远端索引。
            vector.process_chunk = AsyncMock(return_value=None)
            await vector.index_regular_docs()
            self.assertGreaterEqual(vector.process_chunk.await_count, 1)
            metadata = vector.process_chunk.await_args.args[1]
            self.assertIn("product_id", metadata)
            self.assertIn("price", metadata)
            vector.client.upsert.assert_not_called()

    async def test_new_purchase_and_same_request_retry(self):
        passenger_id = self.users[0]["passenger_id"]
        create_flight_order(self.flight_id, passenger_id, idempotency_key="request-a")
        result = create_flight_order(self.flight_id, passenger_id, idempotency_key="request-a")
        self.assertIn("订单已存在", result)
        self.assertEqual(len(list_user_orders(self.users[0]["id"])), 1)
        create_flight_order(self.flight_id, passenger_id, idempotency_key="request-b")
        self.assertEqual(len(list_user_orders(self.users[0]["id"])), 2)

    async def test_same_request_rejects_changed_dates(self):
        passenger_id = self.users[0]["passenger_id"]
        start_date = date.today() + timedelta(days=12)
        create_hotel_order(self.hotel_id, passenger_id, start_date, start_date + timedelta(days=1), idempotency_key="same-request")
        with self.assertRaisesRegex(ValueError, "同一请求标识"):
            create_hotel_order(self.hotel_id, passenger_id, start_date + timedelta(days=2), start_date + timedelta(days=3), idempotency_key="same-request")
        self.assertEqual(len(list_user_orders(self.users[0]["id"])), 1)

    async def test_simultaneous_hotel_booking_keeps_one_reservation(self):
        from concurrent.futures import ThreadPoolExecutor

        def book(user):
            try:
                return create_hotel_order(self.hotel_id, user["passenger_id"])
            except ValueError as error:
                return str(error)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(book, self.users))
        self.assertEqual(sum("创建成功" in result for result in results), 1)
        self.assertEqual(sum("日期冲突" in result for result in results), 1)

    async def test_issued_ticket_cannot_be_cancelled_locally(self):
        passenger_id = self.users[0]["passenger_id"]
        create_flight_order(self.flight_id, passenger_id)
        order = list_user_orders(self.users[0]["id"])[0]
        with get_connection() as conn:
            conn.execute("UPDATE flight_orders SET ticket_status = 'issued' WHERE order_id = %s", (order["id"],))
        with self.assertRaisesRegex(ValueError, "实际出票渠道"):
            cancel_order(order["id"], passenger_id)
        self.assertEqual(get_order_detail(self.users[0]["id"], order["id"])["status"], 3)

    async def test_order_filters_reject_removed_type_and_invalid_status(self):
        client = TestClient(app, raise_server_exceptions=False)
        client.cookies.set("auth_token", create_auth_token(self.users[0]["id"]))
        self.assertEqual(client.get("/orders?order_type=trip").status_code, 422)
        self.assertEqual(client.get("/orders?status=confirmed").status_code, 422)


if __name__ == "__main__":
    unittest.main()
