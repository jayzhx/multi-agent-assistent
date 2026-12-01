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
        roles = list(dict.fromkeys(user["roles"] + ["admin"]))
        conn.execute("UPDATE users SET roles=%s,status='active' WHERE id=%s", (roles, user["id"]))
        audit(conn, user["id"], "bootstrap_admin", "users", user["id"], after={"roles": roles})
    print(f"已授予 {args.username} 管理员权限。")


if __name__ == "__main__":
    main()
