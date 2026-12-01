#!/usr/bin/env python3
"""初始化并验证 PostgreSQL 数据库结构。"""

from pathlib import Path

from backend.app.db.database import get_connection
from backend.app.core.settings import get_settings
from backend.app.scripts.migrate_user_data import migrate_session_files


schema_path = Path(__file__).resolve().parents[1] / "migrations" / "init_postgresql.sql"
settings = get_settings()


def init_database() -> None:
    """执行 PostgreSQL 建表脚本。"""
    schema_sql = schema_path.read_text(encoding="utf-8")
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(schema_sql, prepare=False)
    from backend.app.admin.storage import initialize_schema
    initialize_schema()
    print("PostgreSQL 数据库结构初始化成功。")


def verify_database() -> bool:
    """验证项目需要的核心数据表。"""
    expected_tables = {
        "users",
        "suppliers",
        "products",
        "flight_products",
        "hotel_products",
        "car_products",
        "trip_products",
        "orders",
        "hotel_orders",
        "flight_orders",
        "flight_order_segments",
        "flight_order_passengers",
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

    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = %s
                """
                ,
                (settings.DATABASE_SCHEMA,),
            )
            existing_tables = {row[0] for row in cursor.fetchall()}

    missing_tables = expected_tables - existing_tables
    if missing_tables:
        print(f"缺少数据表：{', '.join(sorted(missing_tables))}")
        return False

    unexpected_tables = existing_tables - expected_tables
    if unexpected_tables:
        print(f"存在未纳入统一结构的表：{', '.join(sorted(unexpected_tables))}")
        return False

    print(f"数据库验证通过，共检查 {len(expected_tables)} 张核心表。")
    return True


if __name__ == "__main__":
    init_database()
    if not verify_database():
        raise SystemExit(1)
    migration = migrate_session_files()
    print(
        "旧会话迁移完成："
        f"扫描 {migration['files']} 个文件，新增 {migration['history']} 条消息、"
        f"{migration['logs']} 条日志。"
    )
