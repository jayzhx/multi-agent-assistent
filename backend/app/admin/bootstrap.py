"""通过本地命令授予已有账号管理员权限。"""
import argparse

from backend.app.admin.storage import audit, initialize_schema
from backend.app.db.database import get_connection


def main():
    parser = argparse.ArgumentParser(description="授予已有账号管理员权限，不创建默认口令。")
    parser.add_argument("--username", required=True)
    args = parser.parse_args()
    initialize_schema()
    with get_connection(rows_as_dict=True) as conn:
        user = conn.execute("SELECT id,roles FROM users WHERE username=%s FOR UPDATE", (args.username,)).fetchone()
        if not user:
            parser.error("该账号不存在，请先注册。")
        conn.execute("UPDATE users SET roles=1,status=1 WHERE id=%s", (user["id"],))
        audit(conn, user["id"], "bootstrap_admin", "users", user["id"], after={"roles": 1, "status": 1})
    print(f"已授予 {args.username} 管理员权限。")


if __name__ == "__main__":
    main()
