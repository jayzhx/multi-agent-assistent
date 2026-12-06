#!/usr/bin/env python3
"""初始化并验证 PostgreSQL 数据库结构。"""

from pathlib import Path

from backend.app.db.database import get_connection
from backend.app.core.settings import get_settings
from backend.app.db.checkpoints import CHECKPOINT_TABLES, checkpoint_saver
from backend.app.scripts.migrate_user_data import migrate_session_files


schema_path = Path(__file__).resolve().parents[1] / "migrations" / "init_postgresql.sql"
settings = get_settings()


def init_database() -> None:
    """执行 PostgreSQL 建表脚本。"""
    schema_sql = schema_path.read_text(encoding="utf-8")
    travel_migration_sql = schema_path.with_name("003_meituan_travel.sql").read_text(encoding="utf-8")
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(schema_sql, prepare=False)
            cursor.execute(travel_migration_sql, prepare=False)
    checkpoint_saver()
    print("PostgreSQL 数据库结构初始化成功。")


def verify_database() -> bool:
    """验证项目需要的核心数据表。"""
    expected_tables = {
        "users",
        "user_sessions",
        "saved_travel_plans",
        "config_resources",
        "knowledge_doc",
        "knowledge_chunks",
        "products",
        "flight_products",
        "hotel_products",
        "car_products",
        "train_products",
        "orders",
        "flight_orders",
        "hotel_orders",
        "car_orders",
        "train_orders",
        "pending_actions",
        "chat_history",
        "operation_log",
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

    expected_tables |= CHECKPOINT_TABLES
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
