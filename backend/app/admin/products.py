"""产品 Excel 的整批校验、预览和事务导入。"""

import hashlib
import io
import json
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from psycopg import IntegrityError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from backend.app.admin.storage import audit
from backend.app.db.database import get_connection
from backend.app.rag.product_index import get_product_index


MAX_UPLOAD = 20 * 1024 * 1024
logger = logging.getLogger(__name__)
MAX_ROWS = 5000
COMMON_FIELDS = "product_code product_type name price active attributes".split()
DETAIL_FIELDS = {
    "flight_products": "flight_no departure_airport arrival_airport scheduled_departure scheduled_arrival".split(),
    "hotel_products": "location room_type checkin_date checkout_date max_guests".split(),
    "car_products": "location vehicle_class seat_count".split(),
}
NOTE_SHEETS = {"待补充资料", "导入说明"}
CHINA_TIME = timezone(timedelta(hours=8))


class ProductRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_code: str = Field(min_length=1, max_length=100)
    product_type: Literal["flight", "hotel", "car"]
    name: str = Field(min_length=1, max_length=200)
    price: Decimal = Field(ge=0, lt=Decimal("10000000000"), max_digits=12, decimal_places=2, allow_inf_nan=False)
    active: bool
    attributes: str

    @field_validator("product_code")
    @classmethod
    def uppercase_code(cls, value):
        if value != value.upper():
            raise ValueError("产品编码必须为大写。")
        return value

    @field_validator("active", mode="before")
    @classmethod
    def boolean_value(cls, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
            return value.strip().lower() in ("true", "1")
        raise ValueError("启停状态必须为 TRUE、FALSE、1 或 0。")

    @field_validator("attributes", mode="before")
    @classmethod
    def json_attributes(cls, value):
        if value is None or value == "":
            return "{}"
        if not isinstance(value, str):
            raise ValueError("attributes 必须为 JSON 对象。")
        def invalid_constant(constant):
            raise ValueError("attributes 不允许非有限数值：" + constant)
        parsed = json.loads(value, parse_float=Decimal, parse_constant=invalid_constant)
        if not isinstance(parsed, dict):
            raise ValueError("attributes 必须为 JSON 对象。")
        pending = [parsed]
        while pending:
            item = pending.pop()
            if isinstance(item, dict):
                pending.extend(item.keys())
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
            elif isinstance(item, str):
                if "\x00" in item:
                    raise ValueError("attributes 不能包含空字符。")
                try:
                    item.encode("utf-8")
                except UnicodeEncodeError as error:
                    raise ValueError("attributes 包含无效 Unicode 字符。") from error
        # 保留校验后的 JSON 原文，避免浮点数往返转换损失精度。
        return value

    @field_validator("*")
    @classmethod
    def no_null_characters(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("字段不能包含空字符。")
        return value


class FlightRow(ProductRow):
    product_type: Literal["flight"]
    flight_no: str = Field(min_length=1, max_length=20)
    departure_airport: str = Field(pattern=r"^[A-Z]{3}$")
    arrival_airport: str = Field(pattern=r"^[A-Z]{3}$")
    scheduled_departure: datetime
    scheduled_arrival: datetime

    @field_validator("scheduled_departure", "scheduled_arrival", mode="before")
    @classmethod
    def flight_time(cls, value):
        if isinstance(value, str):
            if "T" not in value and " " not in value:
                raise ValueError("航班时间必须包含日期和时分。")
            value = datetime.fromisoformat(value.strip())
        if not isinstance(value, datetime):
            raise ValueError("航班时间必须为 Excel 日期时间或 ISO 日期时间。")
        # Excel 原生日期时间不带时区，按模板约定解释为北京时间。
        return value.replace(tzinfo=CHINA_TIME) if value.tzinfo is None else value

    @model_validator(mode="after")
    def valid_flight(self):
        if self.departure_airport == self.arrival_airport:
            raise ValueError("出发机场与到达机场不能相同。")
        if self.scheduled_arrival <= self.scheduled_departure:
            raise ValueError("到达时间必须晚于出发时间，跨日航班须填写次日日期。")
        return self


class HotelRow(ProductRow):
    product_type: Literal["hotel"]
    location: str = Field(min_length=1, max_length=200)
    room_type: str = Field(min_length=1, max_length=100)
    checkin_date: date | None = None
    checkout_date: date | None = None
    max_guests: int = Field(default=2, gt=0, le=2147483647)

    @field_validator("checkin_date", "checkout_date", mode="before")
    @classmethod
    def optional_date(cls, value):
        return None if value == "" else value

    @field_validator("max_guests", mode="before")
    @classmethod
    def default_guests(cls, value):
        return 2 if value is None or value == "" else value

    @model_validator(mode="after")
    def valid_dates(self):
        if (self.checkin_date is None) != (self.checkout_date is None):
            raise ValueError("入住和退房日期必须同时填写或同时留空。")
        if self.checkin_date is not None and self.checkout_date <= self.checkin_date:
            raise ValueError("退房日期必须晚于入住日期。")
        return self


class CarRow(ProductRow):
    product_type: Literal["car"]
    location: str = Field(min_length=1, max_length=200)
    vehicle_class: str = Field(min_length=1, max_length=100)
    seat_count: int | None = Field(default=None, gt=0, le=2147483647)

    @field_validator("seat_count", mode="before")
    @classmethod
    def optional_seats(cls, value):
        return None if value == "" else value


MODELS = {"flight_products": FlightRow, "hotel_products": HotelRow, "car_products": CarRow}


def reject_rows(errors, status_code=422):
    raise HTTPException(status_code, {"message": "产品导入校验未通过，整批未写入。", "error_count": len(errors), "errors": errors[:100]})


def row_error(sheet, row, field, message):
    return {"sheet": sheet, "row": row, "field": field, "message": message}


def parse_workbook(filename, source):
    if Path(filename).suffix.lower() != ".xlsx":
        raise HTTPException(400, "仅支持产品模板格式的 .xlsx 文件。")
    if not source:
        raise HTTPException(400, "导入文件不能为空。")
    if len(source) > MAX_UPLOAD:
        raise HTTPException(413, "文件不能超过 20 MB。")
    try:
        with ZipFile(io.BytesIO(source)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
                raise HTTPException(413, "工作簿解压后不能超过 100 MB。")
        book = load_workbook(io.BytesIO(source), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, KeyError, ValueError, ParseError) as error:
        raise HTTPException(400, "无法读取工作簿，请上传未加密且未损坏的 .xlsx 文件。") from error
    records, errors, codes, flights = [], [], set(), set()
    try:
        ignored = [name for name in book.sheetnames if name in NOTE_SHEETS]
        for name in book.sheetnames:
            if name not in MODELS and name not in NOTE_SHEETS:
                errors.append(row_error(name, 1, "__sheet__", "未知工作表，请使用产品导入模板。"))
        total = 0
        for name, model in MODELS.items():
            if name not in book.sheetnames:
                errors.append(row_error(name, 1, "__sheet__", "缺少产品工作表。"))
                continue
            sheet = book[name]
            if (sheet.max_column or 0) > 64 or (sheet.max_row or 0) > MAX_ROWS + 1:
                errors.append(row_error(name, 1, "__sheet__", "工作表超出 5000 行产品或 64 列的限制。"))
                continue
            rows = sheet.iter_rows(max_row=MAX_ROWS + 2, max_col=max(sheet.max_column or 0, len(COMMON_FIELDS + DETAIL_FIELDS[name])))
            headers = [cell.value.strip() if isinstance(cell.value, str) else cell.value for cell in next(rows, [])]
            expected = COMMON_FIELDS + DETAIL_FIELDS[name]
            present = [value for value in headers if value is not None and value != ""]
            if len(present) != len(set(str(value) for value in present)) or set(present) != set(expected):
                errors.append(row_error(name, 1, "__header__", "表头必须包含且仅包含：" + ", ".join(expected)))
                continue
            for row_number, cells in enumerate(rows, 2):
                if all(cell.value is None or cell.value == "" for cell in cells):
                    continue
                total += 1
                if total > MAX_ROWS:
                    errors.append(row_error(name, row_number, "__row__", "每次最多导入 5000 条产品。"))
                    break
                invalid_cells = [index for index, cell in enumerate(cells) if cell.data_type in ("f", "e") or
                                 ((headers[index] is None or headers[index] == "") and cell.value is not None and cell.value != "")]
                if invalid_cells:
                    errors.extend(row_error(name, row_number, str(headers[index] or "__header__"), "不允许公式、Excel 错误值或无表头的数据。") for index in invalid_cells)
                    continue
                values = {key: cell.value for key, cell in zip(headers, cells) if key}
                try:
                    data = model.model_validate(values).model_dump()
                except ValidationError as error:
                    errors.extend(row_error(name, row_number, ".".join(str(part) for part in issue["loc"]) or "__row__", issue["msg"])
                                  for issue in error.errors())
                    continue
                if data["product_code"] in codes:
                    errors.append(row_error(name, row_number, "product_code", "产品编码在工作簿中重复。"))
                codes.add(data["product_code"])
                if name == "flight_products":
                    key = (data["flight_no"], data["scheduled_departure"])
                    if key in flights:
                        errors.append(row_error(name, row_number, "flight_no", "同一航班号及起飞时间在工作簿中重复。"))
                    flights.add(key)
                records.append({"sheet": name, "row": row_number, "data": data})
        if not records and not errors:
            errors.append(row_error("", 1, "__row__", "工作簿没有可导入的产品。"))
        if errors:
            reject_rows(errors)
        return records, ignored
    except (BadZipFile, InvalidFileException, KeyError, ValueError, ParseError) as error:
        # 只读模式会延迟解析单元格，损坏内容可能在遍历工作表时才暴露。
        raise HTTPException(400, "无法读取工作簿，请上传未加密且未损坏的 .xlsx 文件。") from error
    finally:
        book.close()


def check_conflicts(conn, records):
    existing = {row["product_code"]: row for row in conn.execute(
        "SELECT id,product_code,product_type FROM products WHERE product_code=ANY(%s)",
        ([row["data"]["product_code"] for row in records],)).fetchall()}
    errors = []
    flight_rows = [row for row in records if row["sheet"] == "flight_products"]
    occupied = {}
    if flight_rows:
        occupied = {(row["flight_no"], row["scheduled_departure"]): row["product_code"] for row in conn.execute("""
            SELECT f.flight_no,f.scheduled_departure,p.product_code FROM flight_products f
            JOIN products p ON p.id=f.product_id
            JOIN unnest(%s::text[],%s::timestamptz[]) AS requested(flight_no,scheduled_departure)
              ON requested.flight_no=f.flight_no AND requested.scheduled_departure=f.scheduled_departure""",
            ([row["data"]["flight_no"] for row in flight_rows], [row["data"]["scheduled_departure"] for row in flight_rows])).fetchall()}
    for row in records:
        data = row["data"]
        previous = existing.get(data["product_code"])
        if previous and previous["product_type"] != data["product_type"]:
            errors.append(row_error(row["sheet"], row["row"], "product_type", "已有产品编码不能变更产品类型。"))
        if row["sheet"] == "flight_products":
            owner = occupied.get((data["flight_no"], data["scheduled_departure"]))
            if owner is not None and owner != data["product_code"]:
                errors.append(row_error(row["sheet"], row["row"], "flight_no", "同一航班号及起飞时间已被产品 " + owner + " 使用。"))
    if errors:
        reject_rows(errors, 409)
    return existing


def sync_import_vectors(product_ids):
    # 与导入共用事务锁，并重读已提交的现行产品，避免并发导入把旧内容覆盖回向量库。
    with get_connection(rows_as_dict=True) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('admin-products-import'))")
        rows = []
        for table, fields in DETAIL_FIELDS.items():
            rows.extend(conn.execute(
                f"SELECT p.id,p.product_code,p.product_type,p.name,p.price,p.active,p.attributes,"
                + ",".join(f"d.{field}" for field in fields)
                + f" FROM products p JOIN {table} d ON d.product_id=p.id WHERE p.id=ANY(%s)", (product_ids,)).fetchall())
        return get_product_index().sync_products(rows)


def import_products(filename, source, actor_id, dry_run=True):
    records, ignored = parse_workbook(filename, source)
    current = None
    batch_id = uuid.uuid4().hex
    vector_sync = None
    try:
        with get_connection(rows_as_dict=True) as conn:
            if not dry_run:
                # 串行处理产品导入批次；正式提交时重新检查冲突，不依赖之前的预览结果。
                conn.execute("SELECT pg_advisory_xact_lock(hashtext('admin-products-import'))")
            existing = check_conflicts(conn, records)
            created = sum(row["data"]["product_code"] not in existing for row in records)
            summary = {"total": len(records), "created": created, "updated": len(records) - created,
                       "by_type": {kind: sum(row["data"]["product_type"] == kind for row in records) for kind in ("flight", "hotel", "car")}}
            items = []
            for current in records:
                data = current["data"]
                previous = existing.get(data["product_code"])
                product_id = previous["id"] if previous else None
                if not dry_run:
                    product_id = conn.execute("""INSERT INTO products(product_code,product_type,name,price,active,attributes)
                        VALUES (%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT(product_code) DO UPDATE
                        SET name=EXCLUDED.name,price=EXCLUDED.price,active=EXCLUDED.active,attributes=EXCLUDED.attributes,
                            updated_time=CURRENT_TIMESTAMP RETURNING id""",
                        (data["product_code"], data["product_type"], data["name"], data["price"], data["active"], data["attributes"])).fetchone()["id"]
                    # 表名和字段名全部来自固定模板白名单，外部输入仅作为绑定参数。
                    fields = DETAIL_FIELDS[current["sheet"]]
                    conn.execute(f"INSERT INTO {current['sheet']}(product_id,{','.join(fields)}) "
                                 f"VALUES ({','.join(['%s'] * (len(fields) + 1))}) ON CONFLICT(product_id) DO UPDATE SET "
                                 + ",".join(f"{field}=EXCLUDED.{field}" for field in fields),
                                 (product_id, *(data[field] for field in fields)))
                items.append({"sheet": current["sheet"], "row": current["row"], "product_code": data["product_code"],
                              "product_type": data["product_type"], "product_id": product_id, "action": "updated" if previous else "created"})
            if not dry_run:
                digest = hashlib.sha256(source).hexdigest()
                audit(conn, actor_id, "import_products", "products", digest,
                      details={"product_import_id": batch_id},
                      after={"filename": Path(filename.replace("\\", "/")).name, "sha256": digest, "summary": summary,
                             "vector_sync": {"status": "pending"},
                             "product_codes": [row["data"]["product_code"] for row in records]})
    except IntegrityError:
        # 数据库约束是并发写入的最终保护，必须在事务回滚后返回错误。
        reject_rows([row_error(current["sheet"] if current else "", current["row"] if current else 1,
                               "__row__", "数据库约束冲突，请重新预校验后再提交。")], 409)
    # PostgreSQL 已提交后再调用外部向量服务；失败时保留入库结果，重导同一文件即可幂等重试。
    if not dry_run:
        try:
            vector_sync = {"status": "completed", **sync_import_vectors([item["product_id"] for item in items])}
        except Exception as error:
            logger.warning("产品已入库，但向量同步失败（%s）", type(error).__name__)
            vector_sync = {"status": "failed", "message": "产品已入库，但向量同步失败，请稍后重新导入同一文件重试。"}
        with get_connection() as conn:
            conn.execute("""UPDATE operation_log SET details=jsonb_set(details,'{after_data,vector_sync}',%s::jsonb)
                WHERE action='import_products' AND details->>'product_import_id'=%s""",
                (json.dumps(vector_sync, ensure_ascii=False), batch_id))
    inactive = sum(not row["data"]["active"] for row in records)
    warnings = [f"{inactive} 条产品为停用状态，导入后不会作为在售产品提供。"] if inactive else []
    if vector_sync and vector_sync["status"] == "failed":
        warnings.append(vector_sync["message"])
    return {"valid": True, "dry_run": dry_run, "summary": summary, "items": items, "ignored_sheets": ignored,
            "warnings": warnings, "vector_sync": vector_sync}
