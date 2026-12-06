import io
import json
import unittest
import warnings
from types import SimpleNamespace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from backend.app.admin.routes import router
from backend.app.core.auth_manager import create_auth_token, create_user
from backend.app.db.database import get_connection
from backend.app.tests.test_product_vectors import create_test_product_index


HEADERS = {
    "flight_products": "product_code product_type name price active attributes flight_no departure_airport arrival_airport scheduled_departure scheduled_arrival".split(),
    "hotel_products": "product_code product_type name price active attributes location room_type checkin_date checkout_date max_guests".split(),
    "car_products": "product_code product_type name price active attributes location vehicle_class seat_count".split(),
}
REAL_WORKBOOK = Path(__file__).resolve().parents[3] / "docs/product/广州采集_20261202/广州_产品导入资料_同程携程_20261202_已校验.xlsx"


def workbook_bytes(change=None):
    workbook = Workbook()
    workbook.remove(workbook.active)
    rows = {
        "flight_products": ["TEST-IMPORT-F", "flight", "广州测试航班", 299.5, False, '{"city":"广州","source_url":"https://example.com/flight"}',
                            "CZ9876", "CAN", "PEK", "2026-12-03T23:00:00+08:00", "2026-12-04T02:00:00+08:00"],
        "hotel_products": ["TEST-IMPORT-H", "hotel", "广州测试酒店", 188, False, '{"occupancy_policy":{"adult_limit":2,"child_limit":2}}',
                           "广州市天河区", "大床房", "2026-12-03", "2026-12-04", 4],
        "car_products": ["TEST-IMPORT-C", "car", "广州测试车辆", 78.25, False, '{}', "广州市天河区", "SUV", 5],
    }
    for sheet_name, headers in HEADERS.items():
        sheet = workbook.create_sheet(sheet_name)
        sheet.append(headers)
        sheet.append(rows[sheet_name])
    workbook.create_sheet("待补充资料").append(["只保留为补充资料，不是产品"])
    workbook.create_sheet("导入说明").append(["说明文字，不执行"])
    if change:
        change(workbook)
    source = io.BytesIO()
    workbook.save(source)
    workbook.close()
    return source.getvalue()


class ProductImportTests(unittest.TestCase):
    def setUp(self):
        import uuid
        self.enterContext(warnings.catch_warnings())
        warnings.filterwarnings("ignore", message="Payload indexes have no effect in the local Qdrant.*")
        self.vector_index = create_test_product_index()
        self.addCleanup(self.vector_index.client.close)
        self.enterContext(patch("backend.app.admin.products.get_product_index", return_value=self.vector_index, create=True))
        self.user = create_user("product-import-" + uuid.uuid4().hex[:12], "test-password")
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles=1,status=1 WHERE id=%s", (self.user["id"],))
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        self.client.cookies.set("auth_token", create_auth_token(self.user["id"]))
        self.codes = {"TEST-IMPORT-F", "TEST-IMPORT-H", "TEST-IMPORT-C", "TEST-IMPORT-OTHER"}

    def tearDown(self):
        with get_connection() as conn:
            conn.execute("DELETE FROM products WHERE product_code=ANY(%s)", (list(self.codes),))
            conn.execute("DELETE FROM operation_log WHERE actor_id=%s", (self.user["id"],))
            conn.execute("DELETE FROM users WHERE id=%s", (self.user["id"],))

    def submit(self, source=None, **params):
        return self.client.post("/admin/products/import", params={"filename": "products.xlsx", **params},
                                content=source if source is not None else workbook_bytes(),
                                headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})

    def count_products(self):
        with get_connection() as conn:
            return conn.execute("SELECT count(*) FROM products WHERE product_code=ANY(%s)", (list(self.codes),)).fetchone()[0]

    def test_default_is_validation_without_database_writes(self):
        with patch.object(self.vector_index, "sync_products", side_effect=AssertionError("预校验不能写入向量库")):
            response = self.submit()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertTrue(result["valid"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["summary"], {"total": 3, "created": 3, "updated": 0, "by_type": {"flight": 1, "hotel": 1, "car": 1}})
        self.assertEqual(self.count_products(), 0)
        self.assertEqual(set(result["ignored_sheets"]), {"待补充资料", "导入说明"})
        self.assertIsNone(result.get("vector_sync"))

    def enabled_workbook(self, change=None):
        def enable(book):
            for sheet in HEADERS:
                book[sheet]["E2"] = True
            if change:
                change(book)
        return workbook_bytes(enable)

    def test_confirmed_import_automatically_indexes_enabled_products(self):
        response = self.submit(self.enabled_workbook(), dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result.get("vector_sync"), {"status": "completed", "indexed": 3, "removed": 0})
        identifiers = {item["product_type"]: item["product_id"] for item in result["items"]}
        for kind, collection in (("hotel", "hotels_collection"), ("flight", "flights_collection"), ("car", "car_rentals_collection")):
            points = self.vector_index.client.scroll(collection, limit=10)[0]
            self.assertEqual([point.payload["product_id"] for point in points], [identifiers[kind]])
        with get_connection(rows_as_dict=True) as conn:
            row = conn.execute("SELECT details FROM operation_log WHERE actor_id=%s AND action='import_products'", (self.user["id"],)).fetchone()
        self.assertEqual(row["details"]["after_data"]["vector_sync"], result["vector_sync"])

    def test_reimport_updates_vectors_without_duplicates_and_removes_disabled_products(self):
        self.assertEqual(self.submit(self.enabled_workbook(), dry_run="false").status_code, 200)
        def update(book):
            book["hotel_products"]["C2"] = "广州更新的亲子酒店"
            book["car_products"]["E2"] = False
        response = self.submit(self.enabled_workbook(update), dry_run="false")
        self.assertEqual(response.json().get("vector_sync"), {"status": "completed", "indexed": 2, "removed": 1})
        hotels = self.vector_index.client.scroll("hotels_collection", limit=10)[0]
        self.assertEqual(len(hotels), 1)
        self.assertIn("更新的亲子酒店", hotels[0].payload["content"])
        self.assertEqual(self.vector_index.client.scroll("car_rentals_collection", limit=10)[0], [])

    def test_vector_failure_keeps_committed_products_and_can_retry_by_reimport(self):
        def unavailable(texts):
            self.assertEqual(self.count_products(), 3, "向量同步必须在数据库提交后执行")
            raise RuntimeError("embedding unavailable")
        source = self.enabled_workbook()
        with patch.object(self.vector_index.embeddings, "embed_documents", side_effect=unavailable):
            response = self.submit(source, dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.count_products(), 3)
        result = response.json()
        self.assertEqual(result.get("vector_sync", {}).get("status"), "failed")
        self.assertTrue(any("向量" in warning for warning in result["warnings"]))
        with get_connection(rows_as_dict=True) as conn:
            row = conn.execute("SELECT details FROM operation_log WHERE actor_id=%s AND action='import_products'", (self.user["id"],)).fetchone()
        self.assertEqual(row["details"]["after_data"]["vector_sync"]["status"], "failed")
        retry = self.submit(source, dry_run="false")
        self.assertEqual(retry.json().get("vector_sync", {}).get("status"), "completed")
        self.assertEqual(retry.json()["summary"]["updated"], 3)
        self.assertEqual(self.count_products(), 3)

    def test_disabled_import_does_not_publish_products(self):
        response = self.submit(dry_run="false")
        self.assertEqual(response.json().get("vector_sync"), {"status": "completed", "indexed": 0, "removed": 3})
        self.assertEqual(self.vector_index.client.get_collections().collections, [])

    def test_imported_hotel_is_searchable_and_uses_current_database_price(self):
        response = self.submit(self.enabled_workbook(), dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        hotel_id = next(item["product_id"] for item in response.json()["items"] if item["product_type"] == "hotel")
        with get_connection() as conn:
            conn.execute("UPDATE products SET price=222.50 WHERE id=%s", (hotel_id,))
        with patch("qdrant_client.QdrantClient.get_collections", return_value=SimpleNamespace(collections=[])):
            from backend.app.agents.tools.hotels import hotels_vectordb, search_local_hotels as search_hotels
        with patch.object(hotels_vectordb, "client", self.vector_index.client), \
                patch("backend.app.rag.vectordb.vectordb.generate_embedding", return_value=[1.0, 0.0, 0.0]):
            results = search_hotels.invoke({"query": "广州酒店", "location": "天河区", "limit": 5})
        self.assertEqual([item["id"] for item in results], [hotel_id])
        self.assertEqual(results[0]["price"], 222.5)
        self.assertEqual(results[0]["name"], "广州测试酒店")

    def test_import_upserts_both_product_and_detail_and_preserves_ids(self):
        first = self.submit(dry_run="false")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["summary"]["created"], 3)
        with get_connection(rows_as_dict=True) as conn:
            before = conn.execute("SELECT id,product_code,price,active,attributes FROM products WHERE product_code=ANY(%s)", (list(self.codes),)).fetchall()
            self.assertEqual(conn.execute("SELECT count(*) AS count FROM flight_products").fetchone()["count"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS count FROM hotel_products").fetchone()["count"], 1)
            self.assertEqual(conn.execute("SELECT count(*) AS count FROM car_products").fetchone()["count"], 1)
        self.assertTrue(all(row["active"] is False for row in before))
        self.assertEqual(next(row for row in before if row["product_code"] == "TEST-IMPORT-C")["price"], Decimal("78.25"))
        changed = workbook_bytes(lambda book: setattr(book["car_products"]["D2"], "value", 88.5))
        second = self.submit(changed, dry_run="false")
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["summary"]["updated"], 3)
        self.assertEqual(second.json()["summary"]["created"], 0)
        with get_connection(rows_as_dict=True) as conn:
            after = conn.execute("SELECT id,product_code,price FROM products WHERE product_code=ANY(%s)", (list(self.codes),)).fetchall()
            self.assertEqual({row["product_code"]: row["id"] for row in before}, {row["product_code"]: row["id"] for row in after})
            self.assertEqual(next(row for row in after if row["product_code"] == "TEST-IMPORT-C")["price"], Decimal("88.50"))
            self.assertEqual(conn.execute("SELECT count(*) AS count FROM operation_log WHERE actor_id=%s AND action='import_products'", (self.user["id"],)).fetchone()["count"], 2)

    @unittest.skipUnless(REAL_WORKBOOK.exists(), "本地未提供广州验收工作簿")
    def test_real_guangzhou_workbook_imports_all_41_rows_without_data_loss(self):
        source = REAL_WORKBOOK.read_bytes()
        book = load_workbook(io.BytesIO(source), read_only=True)
        expected = []
        for name in HEADERS:
            for values in list(book[name].values)[1:]:
                if values[0]:
                    row = dict(zip(HEADERS[name], values))
                    expected.append(row)
                    self.codes.add(row["product_code"])
        book.close()
        preview = self.submit(source)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["summary"]["by_type"], {"flight": 9, "hotel": 23, "car": 9})
        self.assertEqual(self.count_products(), 0)
        response = self.submit(source, dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["summary"]["total"], 41)
        with get_connection(rows_as_dict=True) as conn:
            actual = {row["product_code"]: row for row in conn.execute("SELECT * FROM products WHERE product_code=ANY(%s)", (list(self.codes),)).fetchall()}
            for row in expected:
                saved = actual[row["product_code"]]
                self.assertEqual(saved["name"], row["name"])
                self.assertEqual(saved["price"], Decimal(str(row["price"])))
                self.assertEqual(saved["active"], str(row["active"]).strip().lower() in ("true", "1"))
                self.assertEqual(saved["attributes"], json.loads(row["attributes"]))
                detail = conn.execute(f"SELECT * FROM {row['product_type']}_products WHERE product_id=%s", (saved["id"],)).fetchone()
                for field in HEADERS[row["product_type"] + "_products"][6:]:
                    value = row[field]
                    if field.startswith("scheduled_"):
                        value = datetime.fromisoformat(value)
                    elif field in ("checkin_date", "checkout_date"):
                        value = date.fromisoformat(value)
                    self.assertEqual(detail[field], value, (row["product_code"], field))

    def test_invalid_row_rejects_entire_workbook_with_location(self):
        changes = [("D2", -1, "price"), ("D2", 1.001, "price"), ("E2", "false-ish", "active"),
                   ("F2", "[]", "attributes"), ("I2", 1.5, "seat_count"), ("C2", "  ", "name")]
        for cell, value, field in changes:
            with self.subTest(field=field, value=value):
                source = workbook_bytes(lambda book: setattr(book["car_products"][cell], "value", value))
                response = self.submit(source, dry_run="false")
                self.assertEqual(response.status_code, 422, response.text)
                self.assertTrue(any(error["sheet"] == "car_products" and error["row"] == 2 and error["field"] == field for error in response.json()["detail"]["errors"]))
                self.assertEqual(self.count_products(), 0)

    def test_formula_missing_header_and_duplicate_code_are_rejected(self):
        mutations = [lambda book: setattr(book["car_products"]["D2"], "value", "=1+2"),
                     lambda book: setattr(book["car_products"]["D1"], "value", "wrong_price"),
                     lambda book: setattr(book["car_products"]["A2"], "value", "TEST-IMPORT-H")]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                response = self.submit(workbook_bytes(mutate), dry_run="false")
                self.assertEqual(response.status_code, 422, response.text)
                self.assertTrue(response.json()["detail"]["errors"])
                self.assertEqual(self.count_products(), 0)

    def test_type_changes_and_flight_business_key_conflicts_do_not_write(self):
        first = self.submit(dry_run="false")
        self.assertEqual(first.status_code, 200, first.text)
        response = self.submit(workbook_bytes(lambda book: setattr(book["car_products"]["A2"], "value", "TEST-IMPORT-H")))
        self.assertEqual(response.status_code, 422, response.text)
        def change_type(book):
            book["hotel_products"]["A2"] = "TEST-IMPORT-OTHER"
            book["car_products"]["A2"] = "TEST-IMPORT-H"
        for dry_run in ("true", "false"):
            response = self.submit(workbook_bytes(change_type), dry_run=dry_run)
            self.assertEqual(response.status_code, 409, response.text)
            self.assertTrue(any(error["field"] == "product_type" for error in response.json()["detail"]["errors"]))
        source = workbook_bytes(lambda book: setattr(book["flight_products"]["A2"], "value", "TEST-IMPORT-OTHER"))
        for dry_run in ("true", "false"):
            response = self.submit(source, dry_run=dry_run)
            self.assertEqual(response.status_code, 409, response.text)
            self.assertTrue(any(error["sheet"] == "flight_products" for error in response.json()["detail"]["errors"]))
        self.assertEqual(self.count_products(), 3)

    def test_native_excel_dates_and_false_text_are_supported(self):
        def change(book):
            book["flight_products"]["J2"] = datetime(2026, 12, 3, 23)
            book["flight_products"]["K2"] = datetime(2026, 12, 4, 2)
            book["hotel_products"]["I2"] = date(2026, 12, 3)
            book["hotel_products"]["J2"] = date(2026, 12, 4)
            book["car_products"]["E2"] = "FALSE"
        response = self.submit(workbook_bytes(change), dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection() as conn:
            arrival = conn.execute("SELECT scheduled_arrival FROM flight_products").fetchone()[0]
            self.assertEqual(arrival, datetime.fromisoformat("2026-12-04T02:00:00+08:00"))

    def test_blank_optional_values_and_reordered_headers(self):
        def change(book):
            book["hotel_products"]["I2"] = None
            book["hotel_products"]["J2"] = None
            book["hotel_products"]["K2"] = None
            book["car_products"]["I2"] = None
            book["car_products"]["F2"] = None
            sheet = book["car_products"]
            for row in (1, 2):
                first, second = sheet.cell(row, 1).value, sheet.cell(row, 3).value
                sheet.cell(row, 1).value, sheet.cell(row, 3).value = second, first
        response = self.submit(workbook_bytes(change), dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection() as conn:
            self.assertEqual(conn.execute("SELECT checkin_date,checkout_date,max_guests FROM hotel_products").fetchone(), (None, None, 2))
            self.assertIsNone(conn.execute("SELECT seat_count FROM car_products").fetchone()[0])

    def test_date_rules_product_types_and_flight_duplicates(self):
        mutations = [lambda book: setattr(book["flight_products"]["I2"], "value", "CAN"),
                     lambda book: setattr(book["flight_products"]["K2"], "value", "2026-12-03T22:00:00+08:00"),
                     lambda book: setattr(book["hotel_products"]["J2"], "value", "2026-12-02"),
                     lambda book: setattr(book["hotel_products"]["I2"], "value", None),
                     lambda book: setattr(book["car_products"]["B2"], "value", "hotel"),
                     lambda book: book.remove(book["car_products"])]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                response = self.submit(workbook_bytes(mutate), dry_run="false")
                self.assertEqual(response.status_code, 422, response.text)
                self.assertEqual(self.count_products(), 0)
        def duplicate_flight(book):
            values = [cell.value for cell in book["flight_products"][2]]
            values[0] = "TEST-IMPORT-OTHER"
            book["flight_products"].append(values)
        response = self.submit(workbook_bytes(duplicate_flight), dry_run="false")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertTrue(any(error["row"] == 3 and error["field"] == "flight_no" for error in response.json()["detail"]["errors"]))

    def test_upload_size_limit_and_swagger_binary_body(self):
        self.assertEqual(self.submit(b"x" * (20 * 1024 * 1024 + 1)).status_code, 413)
        operation = self.client.get("/openapi.json").json()["paths"]["/admin/products/import"]["post"]
        self.assertIn("requestBody", operation)
        self.assertEqual(operation["requestBody"]["content"]["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"]["schema"],
                         {"type": "string", "format": "binary"})

    def test_attributes_preserve_exact_json_numeric_precision(self):
        attributes = '{"value":0.12345678901234567890123456789,"large":123456789012345678901234567890}'
        source = workbook_bytes(lambda book: setattr(book["car_products"]["F2"], "value", attributes))
        response = self.submit(source, dry_run="false")
        self.assertEqual(response.status_code, 200, response.text)
        with get_connection() as conn:
            saved = conn.execute("SELECT attributes->>'value',attributes->>'large' FROM products WHERE product_code='TEST-IMPORT-C'").fetchone()
        self.assertEqual(saved, ("0.12345678901234567890123456789", "123456789012345678901234567890"))

    def test_attributes_reject_invalid_unicode_before_writing(self):
        for attributes in ('{"value":"\\ud800"}', '{"\\udc00":"invalid key"}', '{"nested":[{"value":"\\u0000"}]}'):
            for dry_run in ("true", "false"):
                with self.subTest(attributes=attributes, dry_run=dry_run):
                    source = workbook_bytes(lambda book: setattr(book["car_products"]["F2"], "value", attributes))
                    response = self.submit(source, dry_run=dry_run)
                    self.assertEqual(response.status_code, 422, response.text)
                    self.assertTrue(any(error["field"] == "attributes" for error in response.json()["detail"]["errors"]))
                    self.assertEqual(self.count_products(), 0)

    def test_malformed_lazy_sheet_returns_bad_request(self):
        original = workbook_bytes()
        changed = io.BytesIO()
        with ZipFile(io.BytesIO(original)) as archive, ZipFile(changed, "w") as output:
            for item in archive.infolist():
                content = archive.read(item.filename)
                if item.filename == "xl/worksheets/sheet3.xml":
                    self.assertIn(b"<v>78.25</v>", content)
                    content = content.replace(b"<v>78.25</v>", b"<v>invalid-number</v>")
                output.writestr(item, content)
        response = self.submit(changed.getvalue(), dry_run="false")
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(self.count_products(), 0)

    def test_audit_failure_rolls_back_all_product_tables(self):
        self.assertEqual(self.submit().status_code, 200)
        with patch("backend.app.admin.products.audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
                self.submit(dry_run="false")
        self.assertEqual(self.count_products(), 0)
        self.assertEqual(self.vector_index.client.get_collections().collections, [])

    def test_admin_authorization_and_file_errors(self):
        token = self.client.cookies.get("auth_token")
        self.client.cookies.clear()
        self.assertEqual(self.submit().status_code, 401)
        self.client.cookies.set("auth_token", token)
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles=2 WHERE id=%s", (self.user["id"],))
        self.assertEqual(self.submit().status_code, 403)
        with get_connection() as conn:
            conn.execute("UPDATE users SET roles=1 WHERE id=%s", (self.user["id"],))
        self.assertEqual(self.submit(b"not a workbook").status_code, 400)
        self.assertEqual(self.submit(b"").status_code, 400)
        self.assertEqual(self.submit(filename="products.csv").status_code, 400)
