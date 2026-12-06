"""在自动创建及清理的隔离数据库中运行后端回归测试。"""

import sys
import unittest
import uuid
from pathlib import Path

from psycopg import sql

from backend.app.core.settings import Config
from backend.app.db.database import get_connection


def main():
    database_name = "travel_test_" + uuid.uuid4().hex[:12]
    print(f"测试数据库：{database_name}", flush=True)
    # 管理连接始终指向原库，只创建和清理本次生成的测试数据库。
    with get_connection() as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(database_name)))
        original_database = Config.DATABASE_NAME
        Config.DATABASE_NAME = database_name
        try:
            schema_path = Path(__file__).resolve().parents[1] / "migrations" / "init_postgresql.sql"
            with get_connection() as conn:
                conn.execute(schema_path.read_text(encoding="utf-8"), prepare=False)
            from backend.app.db.checkpoints import checkpoint_saver
            checkpoint_saver()
            loader = unittest.TestLoader()
            suite = (loader.loadTestsFromNames(sys.argv[1:]) if len(sys.argv) > 1 else
                     loader.discover("backend/app/tests", top_level_dir="."))
            result = unittest.TextTestRunner(verbosity=2).run(suite)
            return 0 if result.wasSuccessful() else 1
        finally:
            from backend.app.db.checkpoints import close_checkpointers
            close_checkpointers()
            Config.DATABASE_NAME = original_database
            # 长时间回归后管理连接可能已超时，清理时重新连接原库。
            with get_connection() as cleanup:
                cleanup.autocommit = True
                cleanup.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name)))


if __name__ == "__main__":
    raise SystemExit(main())
