"""保留用户模版结构，生成深圳全区域产品资料并回读校验。"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
TEMPLATE = BASE.parent / "产品导入模版.xlsx"
OUTPUT = BASE / "深圳_产品导入资料_全区域_20261202.xlsx"
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ET.register_namespace("", NS)
Q = lambda name: "{" + NS + "}" + name
HEADERS = {
    "flight_products": "product_code product_type name price active attributes flight_no departure_airport arrival_airport scheduled_departure scheduled_arrival".split(),
    "hotel_products": "product_code product_type name price active attributes location room_type checkin_date checkout_date max_guests".split(),
    "car_products": "product_code product_type name price active attributes location vehicle_class seat_count".split(),
    "待补充资料": "source_name target_type known_data missing_fields reason source_section source_url".split(),
    "导入说明": "section item description notes".split(),
}

def read_json(name):
    return json.loads((BASE / "sources" / name).read_text(encoding="utf-8"))

def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

def stable_code(kind, *values):
    digest = hashlib.sha256("|".join(str(x) for x in values).encode("utf-8")).hexdigest()[:14].upper()
    return f"SZ-{kind}-CTRIP-{digest}"

def common_attributes(source, section, url, captured_at, district=None):
    result = {"city": "深圳", "source_platform": "携程", "source_file": "sources/" + source,
              "source_section": section, "source_url": url, "captured_at": captured_at,
              "extraction_date": "2026-12-02", "review_status": "pending_review", "currency": "CNY",
              "quote_snapshot_only": True, "sales_authorization": "not_verified",
              "one_quote_per_product": True}
    if district:
        result["district"] = district
    return result

def column_name(number):
    result = ""
    while number:
        number, digit = divmod(number - 1, 26)
        result = chr(65 + digit) + result
    return result

def cell_value(cell):
    if cell.get("t") == "inlineStr":
        return "".join(cell.itertext())
    value = cell.find(Q("v"))
    if value is None:
        return ""
    if cell.get("t") == "b":
        return value.text == "1"
    return Decimal(value.text) if cell.get("t") in ["n", None] else value.text

hotels = read_json("ctrip_hotels.json")
cars = read_json("ctrip_cars.json")
flights = read_json("ctrip_flights.json")
scope = read_json("coverage_scope.json")
districts = scope["districts"]
rows = {name: [] for name in HEADERS}

for hotel in hotels:
    assert not hotel.get("error")
    attributes = common_attributes("ctrip_hotels.json", "酒店详情/实际返回的可订房型方案", hotel["source_url"], hotel["captured_at"], hotel["district"])
    attributes.update({key: hotel[key] for key in [
        "hotel_id", "name", "address", "sale_room_id", "physical_room_id", "guest_policy", "query",
        "meal", "cancellation", "cancel_steps", "payment", "bed", "area", "window", "floor",
        "tags", "rate_labels", "rate_supplier", "member_restricted", "selection_rule", "total_price_info",
    ]})
    attributes["hotel_name"] = attributes.pop("name")
    attributes.update({"pricing_unit": "元/间/晚；1间1晚、2成人0儿童查询", "nights": 1,
                       "price_scope": "实际房型方案价格，非酒店列表起价；未提交订单",
                       "discount_note": "每家酒店只保留一个报价；优先普通可订方案，若所选报价含会员新客等条件则保留原始标签，不拆分重复产品",
                       "child_policy_note": "max_guests为所选方案guestCount；携带儿童时需另核年龄、早餐及加床要求"})
    rows["hotel_products"].append([
        stable_code("HOTEL", hotel["hotel_id"], hotel["sale_room_id"], "20261203", "20261204"),
        "hotel", hotel["name"] + "｜" + hotel["room_type"], Decimal(str(hotel["price"])), False,
        json_text(attributes), hotel["address"], hotel["room_type"], "2026-12-03", "2026-12-04", hotel["max_guests"],
    ])

airport_codes = {"首都国际机场": "PEK", "浦东国际机场": "PVG", "虹桥国际机场": "SHA", "天府国际机场": "TFU", "宝安国际机场": "SZX"}
for flight in flights:
    departure_airport = next(code for label, code in airport_codes.items() if flight["departure_airport_label"].startswith(label))
    arrival_airport = next(code for label, code in airport_codes.items() if flight["arrival_airport_label"].startswith(label))
    departure = datetime.fromisoformat(flight["date"] + "T" + flight["departure_time"] + ":00+08:00")
    arrival_day = datetime.fromisoformat(flight["date"]) + timedelta(days=flight["arrival_day_offset"])
    arrival = datetime.fromisoformat(arrival_day.strftime("%Y-%m-%d") + "T" + flight["arrival_time"] + ":00+08:00")
    attributes = common_attributes("ctrip_flights.json", "到深圳的单程航班/展开后的单一票价方案", flight["source_url"], flight["captured_at"])
    attributes.update({key: flight[key] for key in ["origin_city", "destination_city", "airline", "aircraft", "departure_airport_label", "arrival_airport_label", "arrival_day_offset", "cabin", "fare_terms", "quote_stage"]})
    attributes.update({"cabin_category_code": flight["cabin_code"], "cabin_code_scope": "页面的舱等类别代码，非已经确认的订座子舱位代码",
                       "query": {"date": "2026-12-03", "adults": 1, "children": 0, "infants": 0},
                       "pricing_unit": "元/成人/单程票价，机建燃油及服务费是否包含待核",
                       "tax_fee_inclusion": "not_verified", "timezone": "Asia/Shanghai", "inventory_guaranteed": False})
    if flight["flight_no"] == "9C8955":
        attributes["specific_restrictions"] = ["页面显示限12岁以上预订", "无免费托运行李", "机票+旅游券包方案"]
    rows["flight_products"].append([
        f"SZ-FLIGHT-CTRIP-{flight['flight_no']}-{departure:%Y%m%dT%H%M}", "flight",
        f"{flight['origin_city']}→深圳 {flight['flight_no']} {flight['date']} {flight['departure_time']}",
        Decimal(str(flight["price"])), False, json_text(attributes), flight["flight_no"], departure_airport,
        arrival_airport, departure.isoformat(), arrival.isoformat(),
    ])

for car in cars:
    attributes = common_attributes("ctrip_cars.json", "租车查询结果/单车型单一供应商费用明细", car["source_url"], car["captured_at"], car["district"])
    attributes.update({key: car[key] for key in ["model", "vehicle_code", "transmission", "fuel_type", "license", "luggage", "supplier_code", "store_code", "source_product_id", "pickup_location", "return_location", "pickup_service", "return_service", "protection", "fees", "tags", "car_age", "quote_stage"]})
    attributes.update({"pickup_at": datetime.strptime(car["pickup_at"], "%Y%m%d%H%M%S").isoformat() + "+08:00",
                       "return_at": datetime.strptime(car["return_at"], "%Y%m%d%H%M%S").isoformat() + "+08:00",
                       "rental_hours": 24, "query_driver_age_parameter": car["query_age"],
                       "pricing_unit": "元/次（24小时），已含明细列出的保障、手续费及送取车费用，并减所示优惠",
                       "price_scope": "该车型该供应商完整租期总价；不取营销日均租金",
                       "district_basis": "按取还车服务点归区，不代表供应商门店所在地",
                       "merchant_address": "not_verified", "deposit_and_addons": "押金、油电、违章、超时及可选服务需另核",
                       "discount_note": "同一车型在同一区域仅保留一个方案，不拆分会员价、优惠价等变体"})
    if car["district"] == "大鹏新区":
        attributes["district_normalization"] = scope["dapeng_normalization"]
        attributes["district_source_url"] = scope["dapeng_source"]
    rows["car_products"].append([
        stable_code("CAR", car["district"], car["pickup_location"], car["vehicle_code"], car["supplier_code"], car["store_code"], car["pickup_at"], car["return_at"]),
        "car", f"{car['model']}｜{car['district']}·{car['pickup_location']}｜24小时",
        Decimal(str(car["price"])), False, json_text(attributes),
        f"深圳市{car['district']}·{car['pickup_location']}（取还车服务点）", car["vehicle_class"], car["seat_count"],
    ])

restricted_count = sum(h["member_restricted"] for h in hotels)
rows["待补充资料"] = [
    ["携程入深航班", "flight", json_text({"flight_nos": [f["flight_no"] for f in flights], "date": "2026-12-03", "arrival_airport": "SZX"}), "机建燃油、服务费及最终含税应付额", "已采集展开后的具体票价；未进入订单核对税费，不保证票价等于最终支付总额。", "携程/展开票价", flights[0]["source_url"]],
    ["携程酒店单一报价", "hotel", json_text({"properties": 30, "selected_quotes_with_member_or_new_customer_tags": restricted_count}), "所选报价的优惠适用资格及实时库存", "按要求每家酒店只保留一个方案；会员或新客标签保留在JSON，不拆分多条，也不保证其他账号享受相同价格。", "携程/房型方案", "https://hotels.ctrip.com/"],
    ["携程深圳租车", "car", json_text({"districts": districts, "rows": 30, "rental_hours": 24}), "最终预订页复核、供应商名称与门店地址、押金及取消规则", "所选报价有供应商、门店和产品编号及完整费用明细；送取车服务点不冒充门店地址。", "携程/租车完整费用报价", "https://m.ctrip.com/xtaro/car/h5/home"],
    ["春秋航空9C8955", "flight", json_text({"price": 620, "date": "2026-12-03", "route": "上海虹桥→深圳"}), "旅客资格、券包及行李购买要求", "所选方案显示限12岁以上、无免费托运行李、机票+旅游券包；不能套用其他航司20KG免费托运规则。", "携程/具体票价方案", next(f["source_url"] for f in flights if f["flight_no"] == "9C8955")],
    ["酒店儿童与加床", "hotel", json_text({"query_adults": 2, "query_children": 0, "rooms": 1}), "携带儿童时的年龄、早餐及加床政策", "max_guests从实际方案返回的guestCount读取，没有使用数据库默认值；儿童另按酒店政策核验。", "携程/房型人数规则", "https://hotels.ctrip.com/"],
    ["全部产品", "all", json_text({"city": "深圳", "count": 69, "active": False}), "销售授权、既有编码冲突、导入器端到端验证", "本次只生成本地Excel，未上传、未写库、未预订或支付；平台零售报价不等于供应商结算价。", "交付及启用边界", ""],
]

with zipfile.ZipFile(TEMPLATE) as package:
    parts = {info.filename: package.read(info.filename) for info in package.infolist()}
original_digest = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
notes = [
    ["本次结果", "城市与数据量", "深圳；9条航班、30家酒店各1条房型方案、30条租车，共69条。", "全部active为Excel布尔FALSE，review_status为pending_review。"],
    ["本次结果", "全区域范围", "福田、罗湖、南山、盐田、宝安、龙岗、龙华、坪山、光明及大鹏新区，共10个区域。", "酒店与租车每区各3条；9个行政区加大鹏新区，深汕特别合作区位于汕尾，不计入本次深圳本地范围。"],
    ["本次结果", "不重复拆分优惠", "每家酒店仅一个房型报价；每区同一车型仅一个方案；每个航班仅一个票价。", "优先普通可订报价；所选页面仍附有新客会员等条件时只保留该单条，并在attributes记录限制。"],
    ["来源", "平台", "最终产品全部来自携程正常访问页面及该页面实际返回的商品响应。", "同程触发账号安全验证，用户暂时无法完成；同程候选酒店未作为有报价产品导入。"],
    ["来源", "采集日期", "2026-12-02，北京时间。具体时刻位于attributes.captured_at。", "captured_at用带Z的UTC时间，北京时间加8小时；来源JSON保存在本目录sources。"],
    ["查询条件", "酒店", "2026-12-03入住，2026-12-04退房；1间1晚，2成人0儿童。", "价格取具体可订房型方案；1家酒店仅1行，未按早餐或会员等方案重复扩行。"],
    ["查询条件", "租车", "2026-12-03 19:00取车，2026-12-04 19:00还车；24小时。", "按取还车服务点划分区域，不代表车辆注册地或门店所在地。"],
    ["查询条件", "航班", "2026-12-03出发；北京、上海、成都到深圳各3个不同航班。", "到达机场均为SZX；成都实际起飞机场为TFU天府，不能把查询城市CTU代码当作双流机场。"],
    ["价格", "租车总价", "price保存含明细所列必付费用及所示优惠后的完整租期报价。", "大鹏别克GL8为130租金+100送车+100取车=330元，不能只把130元日均租金写入price。"],
    ["价格", "航班范围", "price是展开后的所选成人单程票价，未确认机建燃油和全部服务费包含范围。", "不把列表最低中转组合价作为直飞价；未提交预订或支付。"],
    ["价格", "酒店限制", f"所选30条方案中，{restricted_count}条仍显示新客、会员等条件。", "已尽量优先普通报价；保留一个真实展示价和原始限制，不用划线参考价伪造普通可售价格。"],
    ["时间", "跨日到达", "5个航班在2026-12-04抵达，其余在12月3日抵达。", "HU7715、ZH9110、HO1889、9C8955、CZ3434已处理+1天，时区为+08:00。"],
    ["区域", "大鹏归类", "大鹏所城取还车服务计入大鹏新区。", "部分POI源文本仍沿用龙岗区；按文旅部门公布所在地规范化，不重复计入龙岗区。"],
    ["编码", "内部编码", "使用SZ-FLIGHT-CTRIP-、SZ-HOTEL-CTRIP-、SZ-CAR-CTRIP-前缀。", "按商品身份及适用时间生成稳定编码；未与数据库已有编码对照。"],
]

# 保留模版通用的字段映射和导入流程，更新与本批资料不符的个别说明。
old_notes = ET.fromstring(parts["xl/worksheets/sheet5.xml"]).find(Q("sheetData"))
keep_sections = {"公共字段映射", "航班明细映射", "酒店明细映射", "租车明细映射", "空值", "字段限制", "导入流程"}
for old_row in list(old_notes)[1:]:
    values = [cell_value(c) for c in old_row]
    if len(values) != 4 or values[0] not in keep_sections:
        continue
    if values[1] == "product_code":
        values[3] = "文本保存，本批69条编码已检查全文件唯一；未检查数据库现有冲突。"
    elif values[1] == "active":
        values[3] = "本批每行均为原生布尔FALSE；复核后再决定是否启用，不改变数据库现有产品状态。"
    elif values[1] == "price":
        values[3] = "金额为Excel数值、显示两位小数；所选实际方案报价的适用条件保存在attributes。"
    elif values[1] == "8. 接口边界":
        values[2:] = ["本次生成并本地校验Excel，未执行实际上传接口或数据库写入。", "字段匹配不等于导入器端到端测试通过。"]
    notes.append(values)
notes.extend([
    ["扩展JSON", "来源与条件", "source_platform、source_file、source_section、source_url、captured_at、district、query及价格条件。", "保持原有列，不新增供应商、品牌、币种等独立列；源中未知内容不编造。"],
    ["校验", "文件与类型", "5张表名、列名和顺序与原模版一致；金额数值、布尔FALSE、JSON对象、长度及日期约束已校验。", "打印区域和筛选范围扩展至实际数据；冻结首行及列宽沿用模版。"],
    ["校验", "区域与商品去重", "10个区域酒店各3家、租车各3款；酒店ID、区内车型及航班号加出发时间均已去重。", "不以相同产品的会员价、原价、早餐价等变体凑数。"],
    ["状态", "未导入与未启用", "辅助表待补充资料、导入说明不作为产品导入。", "文件校验报告见validation_report.json；原模版未修改。"],
])
rows["导入说明"] = notes

styles = ET.fromstring(parts["xl/styles.xml"])
formats = styles.find(Q("cellXfs"))
price_style = len(formats)
new_format = copy.deepcopy(formats[9])
new_format.set("numFmtId", "2")
formats.append(new_format)
formats.set("count", str(len(formats)))
parts["xl/styles.xml"] = ET.tostring(styles, encoding="utf-8")
for index, (name, headers) in enumerate(HEADERS.items(), 1):
    part_name = f"xl/worksheets/sheet{index}.xml"
    root = ET.fromstring(parts[part_name])
    data = root.find(Q("sheetData"))
    assert [cell_value(c) for c in data[0]] == headers, name
    for old_row in list(data)[1:]:
        data.remove(old_row)
    for row_index, values in enumerate(rows[name], 2):
        assert len(values) == len(headers)
        row = ET.SubElement(data, Q("row"), {"r": str(row_index), "ht": "90" if index <= 3 else "66", "customHeight": "1"})
        for column, value in enumerate(values, 1):
            if value is None or value == "":
                continue
            style = price_style if headers[column - 1] == "price" else 9 if isinstance(value, (int, Decimal)) and not isinstance(value, bool) else 7
            cell = ET.SubElement(row, Q("c"), {"r": f"{column_name(column)}{row_index}", "s": str(style)})
            if isinstance(value, bool):
                cell.set("t", "b")
                ET.SubElement(cell, Q("v")).text = "1" if value else "0"
            elif isinstance(value, (int, Decimal)):
                cell.set("t", "n")
                ET.SubElement(cell, Q("v")).text = str(value)
            else:
                cell.set("t", "inlineStr")
                ET.SubElement(ET.SubElement(cell, Q("is")), Q("t")).text = str(value)
    extent = f"A1:{column_name(len(headers))}{len(rows[name]) + 1}"
    root.find(Q("dimension")).set("ref", extent)
    root.find(Q("autoFilter")).set("ref", extent)
    parts[part_name] = ET.tostring(root, encoding="utf-8")
workbook = ET.fromstring(parts["xl/workbook.xml"])
assert [sheet.get("name") for sheet in workbook.find(Q("sheets"))] == list(HEADERS)
for defined in workbook.find(Q("definedNames")):
    if defined.get("name") in ["_xlnm.Print_Area", "_xlnm._FilterDatabase"]:
        name = list(HEADERS)[int(defined.get("localSheetId"))]
        defined.text = f"'{name}'!$A$1:${column_name(len(HEADERS[name]))}${len(rows[name]) + 1}"
parts["xl/workbook.xml"] = ET.tostring(workbook, encoding="utf-8")
with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
    for name, value in parts.items():
        package.writestr(name, value)

# 从实际保存文件重新读取，核对类型、金额、约束和完整覆盖。
saved = {}
with zipfile.ZipFile(OUTPUT) as package:
    assert package.testzip() is None
    for name in package.namelist():
        if name.endswith((".xml", ".rels")):
            ET.fromstring(package.read(name))
    for index, (name, headers) in enumerate(HEADERS.items(), 1):
        root = ET.fromstring(package.read(f"xl/worksheets/sheet{index}.xml"))
        data = root.find(Q("sheetData"))
        assert [cell_value(c) for c in data[0]] == headers
        saved[name] = []
        for row in list(data)[1:]:
            values = {re.sub(r"\d", "", c.get("r")): cell_value(c) for c in row}
            saved[name].append({header: values.get(column_name(column), "") for column, header in enumerate(headers, 1)})
        assert root.find(Q("autoFilter")).get("ref") == root.find(Q("dimension")).get("ref")
        assert root.find(Q("sheetViews")).find(Q("sheetView")).find(Q("pane")).get("state") == "frozen"

codes, flight_keys, hotel_ids, car_keys = set(), set(), set(), set()
coverage = {district: {"hotel": 0, "car": 0} for district in districts}
for sheet in ["flight_products", "hotel_products", "car_products"]:
    for row in saved[sheet]:
        code = row["product_code"]
        assert code and code == code.strip().upper() and len(code) <= 100 and code not in codes
        codes.add(code)
        assert row["product_type"] == sheet.split("_")[0]
        assert row["name"].strip() and len(row["name"]) <= 200
        assert isinstance(row["price"], Decimal) and row["price"].is_finite() and Decimal("0") <= row["price"] <= Decimal("9999999999.99")
        assert row["price"] == row["price"].quantize(Decimal("0.01")) and row["active"] is False
        attributes = json.loads(row["attributes"])
        assert isinstance(attributes, dict) and attributes["review_status"] == "pending_review"
        assert attributes["source_platform"] == "携程" and attributes["source_url"].startswith("https://")
        assert len(row["attributes"]) < 32767
        assert not any(word in row["attributes"] for word in ["routesearchtoken", "_fxpcqlniredt", "x-traceID", "roomUniqueKey", "queryCommonPassenger"])
        if sheet == "flight_products":
            assert all(re.fullmatch(r"[A-Z]{3}", row[k]) for k in ["departure_airport", "arrival_airport"])
            assert row["arrival_airport"] == "SZX" and row["departure_airport"] != "SZX"
            start, end = (datetime.fromisoformat(row[k]) for k in ["scheduled_departure", "scheduled_arrival"])
            assert start.utcoffset() is not None and end > start
            key = (row["flight_no"], row["scheduled_departure"])
            assert key not in flight_keys
            flight_keys.add(key)
        else:
            district = attributes["district"]
            coverage[district][row["product_type"]] += 1
            assert row["location"].strip() and len(row["location"]) <= 200
            if sheet == "hotel_products":
                assert 0 < len(row["room_type"]) <= 100 and row["max_guests"] > 0 and row["max_guests"] == int(row["max_guests"])
                assert datetime.fromisoformat(row["checkout_date"]) > datetime.fromisoformat(row["checkin_date"])
                assert district in attributes["address"], (district, attributes["address"])
                assert attributes["hotel_id"] not in hotel_ids
                hotel_ids.add(attributes["hotel_id"])
            else:
                assert 0 < len(row["vehicle_class"]) <= 100 and row["seat_count"] > 0 and row["seat_count"] == int(row["seat_count"])
                key = (district, attributes["model"])
                assert key not in car_keys
                car_keys.add(key)
                fees = {fee["code"]: Decimal(str(fee["amount"])) for fee in attributes["fees"]}
                assert fees["CAR_RENTAL_FEE"] - fees.get("DISCOUNT", 0) == fees["10001"] == row["price"]
                for fee in attributes["fees"]:
                    if fee["code"] == "CAR_RENTAL_FEE":
                        assert sum(Decimal(str(v["amount"])) for v in fee["detail"]) == Decimal(str(fee["amount"]))
                assert datetime.fromisoformat(attributes["return_at"]) - datetime.fromisoformat(attributes["pickup_at"]) == timedelta(hours=24)
for row in saved["待补充资料"]:
    assert isinstance(json.loads(row["known_data"]), dict)
assert len(codes) == 69 and len(hotel_ids) == 30 and len(car_keys) == 30 and len(flight_keys) == 9
assert all(c["hotel"] >= 3 and c["car"] >= 3 for c in coverage.values())
assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == original_digest
assert all(len(saved[name]) == len(rows[name]) for name in HEADERS)

report = {"output_file": str(OUTPUT), "product_count": 69, "flight_count": 9, "hotel_count": 30, "car_count": 30,
          "coverage": coverage, "origins": dict(Counter(f["origin_city"] for f in flights)),
          "all_flights_inbound_to_shenzhen": True, "one_quote_per_product": True, "all_active_false": True,
          "selected_hotel_quotes_with_restrictions": restricted_count,
          "sheet_rows": {name: len(values) for name, values in saved.items()},
          "template_unchanged": True, "template_sha256": original_digest,
          "output_sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
          "source_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted((BASE / "sources").glob("*.json"))},
          "checks_passed": ["表名表头列序一致", "ZIP与XML有效", "原生数值及布尔FALSE", "JSON对象及字段长度", "全文件编码去重", "30家酒店去重", "区内车型去重", "每区酒店及租车各至少3条", "航班仅到深圳及跨日校验", "租车费项与完整总价勾稽", "冻结首行和扩展筛选打印范围", "未写账号、乘客或追踪令牌"],
          "not_verified": ["实际接口上传与数据库导入", "数据库既有编码冲突", "实时库存及最终应付价", "销售授权", "优惠资格及航班税费", "部分租车门店信息及押金取消细则"]}
(BASE / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
(BASE / "采集说明.md").write_text("""# 深圳全区域产品资料

采集日期：2026-12-02，北京时间。最终产品来源全部为携程；同程安全验证暂时无法完成，候选信息未冒充有报价产品。

共69条：酒店30家各1条房型方案、租车30条、航班9条。覆盖福田、罗湖、南山、盐田、宝安、龙岗、龙华、坪山、光明及大鹏新区，酒店和租车每区各3条。

同一酒店、区内车型、航班只保留一个报价，不按会员、新客或早餐等差价扩行。优先普通可订方案；若所选页面报价仍附会员或新客条件，已保留其原始标签，不能视为任何账号都能取得的通用售价。

酒店查询为2026-12-03入住、2026-12-04退房，1间1晚2成人0儿童。租车为12月3日19:00至4日19:00，包含所列必付费用，押金、油电、违章、超时等另核。

航班为2026-12-03北京、上海、成都到深圳各3班，到达机场均为SZX。成都实际起飞机场是TFU天府；北京为PEK首都，上海包括PVG浦东及SHA虹桥。跨日到达均已写成12月4日。票价税费范围尚未最终核实；9C8955有年龄、托运行李和券包条件，详见JSON及待补充资料。

工作簿保持原模版的5张工作表及产品列名、顺序。全部active为原生布尔FALSE，review_status为pending_review；没有执行上传、数据库写入、预订或支付。详细本地校验报告见validation_report.json，来源记录见sources目录。
""", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
