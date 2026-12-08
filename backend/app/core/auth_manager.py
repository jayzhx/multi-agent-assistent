import base64
import hashlib
import hmac
import os
from typing import Any, Dict, Optional

from itsdangerous import BadSignature, URLSafeSerializer
from psycopg import Connection, IntegrityError

from backend.app.db.database import get_connection as get_database_connection
from backend.app.core.settings import get_settings

secret_key = os.environ.get("AUTH_SIGNING_KEY") or os.environ.get("WEB_APP_SECRET_KEY", "dev-web-app-secret")
serializer = URLSafeSerializer(secret_key, salt="travel-auth")
settings = get_settings()


def get_connection() -> Connection:
    return get_database_connection(rows_as_dict=True)


def row_to_user(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None

    created_time = row["created_time"]
    return {
        "id": row["id"],
        "username": row["username"],
        "passenger_id": f"user-{row['id']}",
        "status": row["status"],
        "roles": row["roles"],
        "created_time": created_time.isoformat() if hasattr(created_time, "isoformat") else created_time,
    }


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return f"{base64.b64encode(salt).decode('utf-8')}${base64.b64encode(password_hash).decode('utf-8')}"


def verify_password(password: str, stored_password: str) -> bool:
    try:
        salt_text, hash_text = stored_password.split("$", maxsplit=1)
        salt = base64.b64decode(salt_text.encode("utf-8"))
        expected_hash = base64.b64decode(hash_text.encode("utf-8"))
    except (ValueError, TypeError):
        return False

    current_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return hmac.compare_digest(current_hash, expected_hash)


def initialize_auth_schema():
    """复用统一建表脚本，避免重新创建旧版用户及管理表。"""
    from backend.app.admin.storage import initialize_schema
    initialize_schema()


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, username, created_time, status, roles FROM users WHERE id = %s", (user_id,))
    user = row_to_user(cursor.fetchone())
    conn.close()
    return user


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username, created_time, status, roles FROM users WHERE username = %s",
        (username,),
    )
    user = row_to_user(cursor.fetchone())
    conn.close()
    return user


def create_user(username: str, password: str, passenger_id: Optional[str] = None) -> Dict[str, Any]:
    normalized_username = username.strip()

    if not normalized_username:
        raise ValueError("用户名不能为空。")
    if len(password) < 6:
        raise ValueError("密码长度不能少于 6 位。")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            INSERT INTO users (username, password, status, roles)
            VALUES (%s, %s, 1, 2)
            RETURNING id
            """,
            (
                normalized_username,
                hash_password(password),
            ),
        )
        user_id = cursor.fetchone()["id"]
        conn.commit()
    except IntegrityError as error:
        conn.rollback()
        conn.close()
        constraint_name = error.diag.constraint_name
        if constraint_name == "users_username_key":
            raise ValueError("该用户名已存在。")
        raise ValueError("注册失败，请检查输入信息。")

    conn.close()
    user = get_user_by_id(user_id)
    if user is None:
        raise ValueError("注册成功，但读取用户信息失败。")
    return user


def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    normalized_username = username.strip()
    if not normalized_username or not password:
        return None

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, username, created_time, password, status, roles
        FROM users
        WHERE username = %s
        """,
        (normalized_username,),
    )
    row = cursor.fetchone()
    conn.close()

    if row is None or row["status"] != 1:
        return None
    if not verify_password(password, row["password"]):
        return None

    return row_to_user(row)


def create_auth_token(user_id: int) -> str:
    return serializer.dumps({"user_id": user_id})


def update_user_profile(user_id: int, username: str) -> Dict[str, Any]:
    """只允许修改当前账号的用户名。"""
    normalized_username = username.strip()
    if not normalized_username or len(normalized_username) > 80:
        raise ValueError("用户名长度应为 1 至 80 个字符。")
    try:
        with get_connection() as conn:
            row = conn.execute(
                """UPDATE users SET username=%s WHERE id=%s AND status=1
                RETURNING id, username, created_time, status, roles""",
                (normalized_username, user_id),
            ).fetchone()
    except IntegrityError as error:
        if error.diag.constraint_name == "users_username_key":
            raise ValueError("该用户名已存在。") from error
        raise ValueError("个人信息保存失败，请检查输入内容。") from error
    if row is None:
        raise ValueError("当前账号不可用，请重新登录。")
    return row_to_user(row)


def change_user_password(user_id: int, current_password: str, new_password: str) -> None:
    """核对当前密码后更新哈希，防止并发修改绕过旧密码校验。"""
    if len(new_password) < 6:
        raise ValueError("密码长度不能少于 6 位。")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT password FROM users WHERE id=%s AND status=1 FOR UPDATE",
            (user_id,),
        ).fetchone()
        if row is None:
            raise ValueError("当前账号不可用，请重新登录。")
        if not verify_password(current_password, row["password"]):
            raise ValueError("当前密码不正确。")
        conn.execute("UPDATE users SET password=%s WHERE id=%s", (hash_password(new_password), user_id))


def get_user_from_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    if not token:
        return None

    try:
        payload = serializer.loads(token)
    except BadSignature:
        return None

    user_id = payload.get("user_id")
    if not isinstance(user_id, int):
        return None

    user = get_user_by_id(user_id)
    return user if user and user["status"] == 1 else None
