import re
import unittest
from pathlib import Path

from backend.app.db.database import get_connection


EXPECTED_TABLES = {
    "users",
    "suppliers",
    "products",
    "flight_products",
    "hotel_products",
    "car_products",
    "trip_products",
    "orders",
    "flight_orders",
    "flight_order_segments",
    "flight_order_passengers",
    "hotel_orders",
    "car_orders",
    "trip_orders",
    "order_status_history",
    "supplier_booking_attempts",
    "user_sessions",
    "chat_history",
    "pending_actions",
    "operation_logs",
    "admin_resources",
    "admin_documents",
    "admin_chunks",
    "admin_audit",
}
EXPECTED_SCHEMA = "travel"


class UnifiedDatabaseSchemaTests(unittest.TestCase):
    def test_initialization_script_defines_only_target_tables(self):
        schema_path = Path(__file__).resolve().parents[1] / "migrations" / "init_postgresql.sql"
        schema_sql = schema_path.read_text(encoding="utf-8")
        schema_sql += (schema_path.parents[1] / "admin" / "schema.sql").read_text(encoding="utf-8")
        table_names = set(
            re.findall(r"CREATE TABLE IF NOT EXISTS (?:travel\.)?([a-z_]+)", schema_sql)
        )

        self.assertIn("CREATE SCHEMA IF NOT EXISTS travel", schema_sql)
        self.assertEqual(table_names, EXPECTED_TABLES)

    def test_connection_prefers_travel_schema(self):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SHOW search_path")
                search_path = cursor.fetchone()[0]

        self.assertTrue(search_path.startswith("travel"))

    def test_database_contains_only_target_tables_in_travel_schema(self):
        with get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT tablename
                    FROM pg_tables
                    WHERE schemaname = %s
                    """
                    ,
                    (EXPECTED_SCHEMA,),
                )
                table_names = {row[0] for row in cursor.fetchall()}

        self.assertEqual(table_names, EXPECTED_TABLES)


if __name__ == "__main__":
    unittest.main()
