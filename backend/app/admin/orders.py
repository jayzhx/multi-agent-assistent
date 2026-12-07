"""管理员直接维护原订单，不创建用户审批会话。"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import HTTPException
from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.admin.storage import audit
from backend.app.db.database import get_connection
from backend.app.services.order_service import CENT, MAX_AMOUNT, ensure_available, serialize_order, to_utc_datetime
from backend.app.services.travel_quotes import seal_booking_snapshot


class OrderEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    start_date: date | None = None
    end_date: date | None = None
    passengers: list[str] | None = Field(default=None, min_length=1, max_length=99)
    passenger_phones: list[str] | None = Field(default=None, min_length=1, max_length=99)
    passenger_phone: str | None = Field(default=None, max_length=50)
    guest_names: list[str] | None = Field(default=None, min_length=1, max_length=99)
    room_count: int | None = Field(default=None, ge=1, le=99, strict=True)
    adult_count: int | None = Field(default=None, ge=1, le=99, strict=True)
    child_count: int | None = Field(default=None, ge=0, le=99, strict=True)
    child_ages: list[Annotated[int, Field(ge=0, le=17, strict=True)]] | None = Field(default=None, max_length=99)
    special_requests: str | None = Field(default=None, max_length=2000)
    driver_name: str | None = Field(default=None, min_length=1, max_length=100)
    driver_phone: str | None = Field(default=None, max_length=100)
    pickup_location: str | None = Field(default=None, min_length=1, max_length=200)
    return_location: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("passengers", "guest_names")
    @classmethod
    def validate_names(cls, values):
        if values is not None and any(not name or len(name) > 100 for name in values):
            raise ValueError("姓名不能为空，且不能超过 100 字。")
        return values

    @field_validator("passenger_phones")
    @classmethod
    def validate_phones(cls, values):
        if values is not None and any(not re.fullmatch(r"\+?[0-9][0-9 ()-]{5,23}[0-9]", phone)
                                     or not 7 <= len(re.sub(r"\D", "", phone)) <= 15 for phone in values):
            raise ValueError("请填写有效的乘车人联系电话。")
        return values


def read_order(conn, order_id):
    order = conn.execute("SELECT * FROM orders WHERE id=%s FOR UPDATE", (order_id,)).fetchone()
    if not order:
        raise HTTPException(404, "订单不存在。")
    if order["order_type"] not in ("flight", "train", "hotel", "car"):
        raise HTTPException(400, "不支持的订单类型。")
    detail = conn.execute(f"SELECT * FROM {order['order_type']}_orders WHERE order_id=%s", (order_id,)).fetchone()
    return {**serialize_order(order), "detail": serialize_order(detail) if detail else None}


def write_detail(conn, kind, order_id, fields):
    # 表名和列名仅来自订单类型及下方的固定字段集合，业务值始终参数化。
    assignments = ", ".join(f"{key}=%s" for key in fields)
    values = [Jsonb(value) if isinstance(value, list) else value for value in fields.values()]
    conn.execute(f"UPDATE {kind}_orders SET {assignments} WHERE order_id=%s", (*values, order_id))


def manage_order(order_id, actor_id, payload=None):
    with get_connection(rows_as_dict=True) as conn:
        before = read_order(conn, order_id)
        kind, detail = before["order_type"], before["detail"]
        transport = kind in ("flight", "train")
        if payload is None and before["status"] == 4:
            return before
        if before["status"] not in (1, 2, 3):
            raise HTTPException(400, "当前订单状态不可修改或取消。")
        if transport and detail and detail["ticket_status"] == "issued":
            raise HTTPException(400, "已出票订单请通过实际出票渠道办理变更或退票。")
        if payload is None:
            if transport and detail:
                write_detail(conn, kind, order_id, {"ticket_status": "cancelled"})
            conn.execute("""UPDATE orders SET status=4,cancelled_time=CURRENT_TIMESTAMP,
                updated_time=CURRENT_TIMESTAMP WHERE id=%s""", (order_id,))
        else:
            if not detail:
                raise HTTPException(400, "订单明细不存在，无法修改。")
            fields = payload.model_dump(exclude_unset=True, exclude_none=True)
            allowed = ({"passengers", "passenger_phones"} if kind == "train" else
                       {"passengers", "passenger_phone"} if kind == "flight" else
                       {"start_date", "end_date", "guest_names", "room_count", "adult_count", "child_count", "child_ages", "special_requests"} if kind == "hotel" else
                       {"start_date", "end_date", "driver_name", "driver_phone", "pickup_location", "return_location"})
            if not fields or fields.keys() - allowed:
                raise HTTPException(422, "请仅修改当前订单原表单中的有效字段。")
            snapshot = dict(before["booking_snapshot"] or {})
            start_at, end_at = before["service_start_at"], before["service_end_at"]
            unit_price = Decimal(str(detail["unit_price"]))
            if kind == "hotel" and (snapshot.get("source") == "rolling" or "child_ages" in fields):
                ages = fields.pop("child_ages", snapshot.get("child_ages") or [])
                if len(ages) != fields.get("child_count", detail["child_count"]):
                    raise HTTPException(422, "请填写每间房每位儿童的年龄（0～17 岁），年龄数量须与儿童人数一致。")
                snapshot["child_ages"] = ages
            if transport:
                names = fields.get("passengers", detail["passengers"])
                phones = fields.pop("passenger_phones", snapshot.get("passenger_phones"))
                if kind == "train" and phones is not None:
                    if len(phones) != len(names):
                        raise HTTPException(422, "每位乘车人须对应一个联系电话。")
                    snapshot["passenger_phones"] = phones
                total = unit_price * len(names)
                if kind == "flight":
                    fields["passenger_name"] = names[0]
                else:
                    fields["total_amount"] = total
            else:
                start_key, end_key = ("checkin_date", "checkout_date") if kind == "hotel" else ("pickup_at", "return_at")
                old_start, old_end = detail[start_key], detail[end_key]
                start = fields.pop("start_date", date.fromisoformat(old_start[:10]))
                end = fields.pop("end_date", date.fromisoformat(old_end[:10]))
                if end <= start:
                    raise HTTPException(422, "结束日期须晚于开始日期。")
                nights = (end - start).days
                product_id = detail[f"{kind}_product_id"]
                product = conn.execute("SELECT attributes FROM products WHERE id=%s FOR UPDATE", (product_id,)).fetchone()
                if kind == "hotel":
                    start_at, end_at = to_utc_datetime(start), to_utc_datetime(end)
                    fields.update(checkin_date=start, checkout_date=end)
                    rooms = fields.get("room_count", detail["room_count"])
                    # 全程报价保留原每间总价；晚数改变时按订单原每晚单价计算本地金额。
                    old_nights = (date.fromisoformat(old_end) - date.fromisoformat(old_start)).days
                    stay = Decimal(str(detail["total_amount"])) / detail["room_count"] if snapshot.get("price_basis") == "per_room_stay" and nights == old_nights else unit_price * nights
                    total = stay * rooms
                    if snapshot.get("price_basis") == "per_room_stay":
                        snapshot["room_stay_amount"] = str(stay)
                else:
                    # 日期修改保留原取还车时刻，避免表单回填时静默清零时间。
                    start_at = datetime.fromisoformat(old_start).replace(year=start.year, month=start.month, day=start.day)
                    end_at = datetime.fromisoformat(old_end).replace(year=end.year, month=end.month, day=end.day)
                    fields.update(pickup_at=start_at, return_at=end_at, day_counts=nights)
                    total = unit_price * nights
                if product["attributes"].get("source") not in ("meituan", "rolling"):
                    with conn.cursor(row_factory=tuple_row) as cursor:
                        try:
                            ensure_available(cursor, kind, product_id, start_at, end_at, order_id)
                        except ValueError as error:
                            raise HTTPException(409, str(error)) from error
                fields["total_amount"] = total
            total = total.quantize(CENT)
            if not 0 <= total <= MAX_AMOUNT:
                raise HTTPException(422, "修改后的订单金额超出有效范围。")
            write_detail(conn, kind, order_id, fields)
            if snapshot:
                snapshot.update({key: value.isoformat() if hasattr(value, "isoformat") else value
                                 for key, value in fields.items() if key != "total_amount"})
                snapshot.update(total_amount=str(total), service_start_at=start_at.isoformat() if hasattr(start_at, "isoformat") else start_at,
                                service_end_at=end_at.isoformat() if hasattr(end_at, "isoformat") else end_at)
                if "_signature" in snapshot:
                    snapshot = seal_booking_snapshot(snapshot)
            conn.execute("""UPDATE orders SET total_amount=%s,service_start_at=%s,service_end_at=%s,
                booking_snapshot=%s,updated_time=CURRENT_TIMESTAMP WHERE id=%s""",
                (total, start_at, end_at, Jsonb(snapshot) if snapshot else None, order_id))
        after = read_order(conn, order_id)
        audit(conn, actor_id, "cancel_order" if payload is None else "update_order", "orders", order_id,
              category="order", before=before, after=after)
    return after
