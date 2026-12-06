from uuid import UUID

from psycopg.types.json import Jsonb

from backend.app.db.database import get_connection


def save_travel_plan(user_id: int, save_key: UUID, plan: dict) -> dict:
    """同一用户的保存键只新增一次，禁止覆盖已有快照。"""
    with get_connection(rows_as_dict=True) as connection:
        saved = connection.execute(
            """INSERT INTO travel.saved_travel_plans (user_id, save_key, plan)
            VALUES (%s, %s, %s) ON CONFLICT (user_id, save_key) DO NOTHING
            RETURNING id, created_time, plan""",
            (user_id, save_key, Jsonb(plan)),
        ).fetchone()
        if saved is None:
            saved = connection.execute(
                "SELECT id, created_time, plan FROM travel.saved_travel_plans WHERE user_id=%s AND save_key=%s",
                (user_id, save_key),
            ).fetchone()
            if saved["plan"] != plan:
                raise ValueError("该保存请求已对应其他方案，请使用新的保存请求。")
        return saved


def list_saved_travel_plans(user_id: int, page: int, page_size: int) -> dict:
    with get_connection(rows_as_dict=True) as connection:
        total = connection.execute(
            "SELECT count(*) AS total FROM travel.saved_travel_plans WHERE user_id=%s", (user_id,),
        ).fetchone()["total"]
        plans = connection.execute(
            """SELECT id, plan->>'title' AS title, plan#>>'{request,origin}' AS origin,
                plan#>>'{request,destination}' AS destination, (plan#>>'{request,days}')::int AS days,
                (plan#>>'{request,traveler_count}')::int AS traveler_count,
                plan#>'{budget,total}' AS total, created_time
            FROM travel.saved_travel_plans WHERE user_id=%s
            ORDER BY created_time DESC, id DESC LIMIT %s OFFSET %s""",
            (user_id, page_size, (page - 1) * page_size),
        ).fetchall()
        return {"plans": plans, "pagination": {"page": page, "page_size": page_size, "total": total}}


def get_saved_travel_plan(user_id: int, plan_id: int) -> dict | None:
    with get_connection(rows_as_dict=True) as connection:
        return connection.execute(
            "SELECT id, created_time, plan FROM travel.saved_travel_plans WHERE user_id=%s AND id=%s",
            (user_id, plan_id),
        ).fetchone()
