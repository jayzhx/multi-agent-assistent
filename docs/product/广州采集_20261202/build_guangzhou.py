"""按原模版生成广州产品资料，并独立回读校验。"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
TEMPLATE = BASE.parent / "产品导入模版.xlsx"
OUTPUT = BASE / "广州_产品导入资料_同程携程_20261202_已校验.xlsx"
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

def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

def read_json(name):
    return json.loads((BASE / "sources" / name).read_text(encoding="utf-8"))

def identity_hash(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12].upper()

def source_attributes(platform, source_file, source_section, url, captured_at, district=None):
    result = {
        "city": "广州", "source_platform": platform, "source_file": source_file,
        "source_section": source_section, "source_url": url, "captured_at": captured_at,
        "extraction_date": "2026-12-02", "review_status": "pending_review", "currency": "CNY",
        "quote_snapshot_only": True, "sales_authorization": "not_verified",
    }
    if district:
        result["district"] = district
    return result

rows = {name: [] for name in HEADERS}
hotel_source = read_json("ly_hotels.json")
flight_source = read_json("ly_flights.json")
car_source = read_json("ctrip_cars.json")
hotel_count = defaultdict(set)

for hotel in hotel_source["hotels"]:
    hotel_name = hotel["title"].split(",地址：")[0]
    source_url = "https://www.ly.com/hotel/hoteldetail?" + urlencode({
        "hotelId": hotel["hotelId"], "inDate": "2026-12-03", "outDate": "2026-12-04", "roomNum": 1,
    })
    if not hotel["rooms"]:
        rows["待补充资料"].append([
            hotel_name, "hotel", json_text({"city": "广州", "district": hotel["district"], "hotel_id": hotel["hotelId"], "address": hotel["address"], "query": hotel_source["hotel_query"]}),
            "room_type,price,max_guests", "查询日期未返回匹配房型，未生成产品；不算作该区已采集酒店。", "同程/酒店详情", source_url,
        ])
        continue
    hotel_count[hotel["district"]].add(hotel["hotelId"])
    for room in hotel["rooms"]:
        spec = room["specification"]
        split_capacity = re.search(r"(\d+)成人\s*(\d+)儿童", spec)
        total_capacity = re.search(r"可入住(\d+)人", spec)
        if split_capacity:
            adults, children = map(int, split_capacity.groups())
            capacity = adults + children
            occupancy = {"adult_limit": adults, "child_limit": children, "combined_limit": capacity,
                         "child_age_and_bed_policy": "not_verified", "note": "max_guests按成人加儿童总上限保存，不代表同等数量成人；启用前必须执行成人及儿童分别限额。"}
        elif total_capacity:
            capacity = int(total_capacity.group(1))
            occupancy = {"combined_limit": capacity, "adult_child_split": "not_stated"}
        else:
            raise ValueError("未找到真实入住上限：" + spec)
        for plan in room["plans"]:
            # 删除划线参考价后，仅匹配实际售价，避免误取原价或优惠金额。
            price_html = re.sub(r'<span[^>]*class="original-price"[^>]*>.*?</span>', "", plan["price_html"], flags=re.S)
            amount_match = re.search(r'class="currency"[^>]*>\s*[¥￥]\s*</span>\s*([\d,]+(?:\.\d+)?)', price_html)
            if not amount_match:
                raise ValueError("实际售价无法定位：" + plan["price_text"])
            price = Decimal(amount_match.group(1).replace(",", ""))
            restricted = "学生专享" in plan["price_text"]
            suffix = plan["rate_plan"] + ("/学生专享" if restricted else "")
            code = "GZ-HOTEL-LY-" + hotel["hotelId"] + "-" + identity_hash(room["room_type"], plan["rate_plan"], plan["meal"], plan["cancellation"], restricted)
            attributes = source_attributes("同程旅行", "sources/ly_hotels.json", "酒店详情/房型及售卖方案", source_url, hotel["captured_at"], hotel["district"])
            attributes.update({
                "hotel_id": hotel["hotelId"], "hotel_name": hotel_name, "address": hotel["address"],
                "room_specification": spec, "occupancy_policy": occupancy,
                "query": hotel_source["hotel_query"], "nights": 1, "rooms": 1,
                "pricing_unit": "元/间/晚；查询为1间1晚、1成人", "price_scope": "详情页该房型方案展示价，未进入订单最终核价",
                "rate_plan": plan["rate_plan"], "rate_additional_text": plan["meal"],
                "cancellation_rules": plan["cancellation"], "reference_price_text": plan["price_text"],
                "booking_status_at_capture": plan["booking_status"],
                "discount_eligibility": "按原文保留；会员、新客、限时等优惠不保证其他账户可享",
                "eligibility_requirements": ["学生资格", "至多1间", "至少提前1天预订"] if restricted else [],
                "restricted_quote": restricted,
            })
            deadline = re.search(r"(入住日|今天)(\d{1,2}:\d{2})前", plan["cancellation"])
            if deadline:
                deadline_day = "2026-12-03" if deadline.group(1) == "入住日" else "2026-12-02"
                attributes["free_cancellation_deadline"] = deadline_day + "T" + deadline.group(2) + ":00+08:00"
            rows["hotel_products"].append([
                code, "hotel", f"{hotel_name}｜{room['room_type']}｜{suffix}", price, False, json_text(attributes),
                "广州市" + hotel["address"], room["room_type"], "2026-12-03", "2026-12-04", capacity,
            ])
            if restricted:
                rows["待补充资料"].append([
                    hotel_name + "／" + room["room_type"] + "／学生方案", "hotel", json_text({"product_code": code, "price": float(price), "restrictions": attributes["eligibility_requirements"]}),
                    "学生资格及优惠适用验证", "已保留受限报价并标注学生专享；不得作为所有用户通用售价。", "同程/学生专享房价", source_url,
                ])

for route in flight_source["routes"]:
    for flight in route["flights"]:
        flight_no = re.search(r"([A-Z0-9]{2}\d{3,4})$", flight["airline_flight"]).group(1)
        departure = datetime.fromisoformat(route["date"] + "T" + flight["departure_time"] + ":00+08:00")
        offset = int(re.search(r"\d+", flight["arrival_day_offset"]).group()) if flight["arrival_day_offset"] else 0
        arrival_day = datetime.fromisoformat(route["date"]) + timedelta(days=offset)
        arrival = datetime.fromisoformat(arrival_day.strftime("%Y-%m-%d") + "T" + flight["arrival_time"] + ":00+08:00")
        price = Decimal(re.search(r"[\d.]+", flight["fare_price"]).group())
        source_url = f"https://www.ly.com/flights/itinerary/oneway/CAN-{route['destination_code']}?date={route['date']}"
        attributes = source_attributes("同程旅行", "sources/ly_flights.json", "广州单程航班/展开后的具体舱位", source_url, route["captured_at"])
        attributes.update({
            "destination_city": route["route"], "airline_flight": flight["airline_flight"], "aircraft": flight["aircraft"],
            "departure_airport_label": flight["departure_airport"], "arrival_airport_label": flight["arrival_airport"],
            "cabin": flight["cabin"], "cabin_code": flight["cabin_code"], "fare_terms": flight["fare_terms"],
            "pricing_unit": "元/单程票价；税费及服务费范围未核实", "tax_fee_inclusion": "not_verified",
            "price_scope": "展开舱位后的具体票价，不是航班列表起价；未进入订单核对含税总额",
            "arrival_day_offset": offset, "timezone": "Asia/Shanghai", "inventory_guaranteed": False,
        })
        rows["flight_products"].append([
            f"GZ-FLIGHT-LY-{flight_no}-{departure:%Y%m%dT%H%M}", "flight",
            f"广州→{route['route']} {flight_no} {route['date']} {flight['departure_time']} {flight['cabin_code']}舱",
            price, False, json_text(attributes), flight_no, "CAN", route["destination_code"], departure.isoformat(), arrival.isoformat(),
        ])

for car in car_source:
    pickup = datetime.strptime(car["pickup_at"], "%Y%m%d%H%M%S").isoformat() + "+08:00"
    returned = datetime.strptime(car["return_at"], "%Y%m%d%H%M%S").isoformat() + "+08:00"
    attributes = source_attributes("携程", "sources/ctrip_cars.json", "租车查询结果/该供应商费用明细", car["source_url"], car["captured_at"], car["district"])
    attributes.update({k: car[k] for k in ["model", "vehicle_code", "transmission", "fuel_type", "license", "luggage", "supplier_code", "store_code", "source_product_id", "pickup_service", "return_service", "fees", "tags", "quote_stage"]})
    if car["supplier_name"]:
        attributes["supplier_name"] = car["supplier_name"]
    if car["query_age"] is not None:
        attributes["query_driver_age_parameter"] = car["query_age"]
    attributes.update({
        "pickup_location": car["pickup_location"], "return_location": car["return_location"],
        "pickup_at": pickup, "return_at": returned, "rental_hours": 24,
        "pricing_unit": "元/次（本次24小时）；含基础保障及车行手续费、减所示优惠后的总价",
        "price_scope": "同一查询结果内、单一车型和供应商的完整费用报价，不取营销日均租金",
        "protection_plan": "基础保障" if car["protection"] == "BAS" else car["protection"],
        "district_basis": "按查询取还车服务点归区，不代表供应商门店或车辆注册地位于该区",
        "merchant_address": "not_verified", "deposit_and_addons": "押金及油电、违章、超时等费用不在本次租期报价内，须另核",
        "discount_eligibility": "所示优惠为采集时查询条件；重新核价后才能作为最终售价",
        "cancellation_rules": "仅保留平台原始标签；准确截止时间和责任以对应报价页核验为准",
    })
    rows["car_products"].append([
        "GZ-CAR-CTRIP-" + identity_hash(car["district"], car["pickup_location"], car["vehicle_code"], car["supplier_code"], car["store_code"], car["source_product_id"], car["pickup_at"], car["return_at"]),
        "car", f"{car['model']}｜{car['district']}·{car['pickup_location']}｜24小时基础保障",
        Decimal(str(car["price"])), False, json_text(attributes),
        f"广州市{car['district']}·{car['pickup_location']}（取还车服务点）", car["vehicle_class"], car["seat_count"],
    ])

rows["待补充资料"].extend([
    ["同程广州出发9个航班", "flight", json_text({"city": "广州", "flights": [r[6] for r in rows['flight_products']], "date": "2026-12-03"}), "税费、服务费及出票最终总额", "所选舱位票价已采集，但未确认是否含机建燃油等税费；启用前逐条复核。", "同程/展开舱位报价", "https://www.ly.com/flights/itinerary/oneway/CAN-PEK?date=2026-12-03"],
    ["同程酒店入住规则", "hotel", json_text({"districts": ["天河区", "海珠区", "番禺区"], "rows": len(rows['hotel_products'])}), "儿童年龄、加床及早餐细则；会员及新客优惠资格", "max_guests中成人与儿童不得互换；分项限额已在attributes.occupancy_policy保存，启用前检查程序是否执行。", "同程/房型及优惠规则", "https://www.ly.com/hotel/"],
    ["携程广州三区9个租车产品", "car", json_text({"pickup_points": ["广州东站", "海珠客运招呼站", "广州南站-P6停车场"], "rental_hours": 24}), "最终预订页复核、供应商名称及门店地址、押金、取消截止时间及超额收费规则", "保留了同车型同供应商的完整列表费用报价和可追溯编号；未逐条进入最终预订页核价，未知字段未编造。", "携程/租车列表及费用明细", "https://m.ctrip.com/xtaro/car/h5/home"],
    ["全部采集产品", "all", json_text({"city": "广州", "source_platforms": ["同程旅行", "携程"], "active": False}), "销售授权、实时库存、业务加价规则及导入器端到端验证", "平台零售报价快照不等于供应商协议结算价；新编码未与数据库对照，实际启用或上架前复核。", "采集边界及导入状态", ""],
])

def cell_value(cell):
    if cell.get("t") == "inlineStr":
        return "".join(cell.itertext())
    value = cell.find(Q("v"))
    if value is None:
        return ""
    if cell.get("t") == "b":
        return value.text == "1"
    if cell.get("t") == "n" or cell.get("t") is None:
        return Decimal(value.text)
    return value.text

original_digest = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
with zipfile.ZipFile(TEMPLATE) as package:
    parts = {info.filename: package.read(info.filename) for info in package.infolist()}

# 沿用模版字段映射及原有行样式，只更新本次广州采集相关说明。
note_root = ET.fromstring(parts["xl/worksheets/sheet5.xml"])
old_notes = [[cell_value(c) for c in r] for r in note_root.find(Q("sheetData"))][1:]
note_updates = {
    "城市 / schema": ("广州 / travel。产品类别为flight、hotel、car。", "按用户提供的原模版生成副本；未执行SQL或上传导入。"),
    "flight_products有效行数": (len(rows["flight_products"]), "广州出发至北京首都、上海虹桥、成都双流，各3个不同航班；具体舱位票价，含税范围待复核。"),
    "hotel_products有效行数": (len(rows["hotel_products"]), "9家不同酒店，天河/海珠/番禺各3家；每行代表具体房型及售卖方案，含1条学生受限报价。"),
    "car_products有效行数": (len(rows["car_products"]), "取还车点覆盖天河/海珠/番禺，每区3款不同车型；按24小时完整费用总价采集。"),
    "待补充资料记录数": (len(rows["待补充资料"]), "辅助表只记录缺口及复核事项，不作为产品导入。"),
    "source_file": ("sources/ly_hotels.json；sources/ly_flights.json；sources/ctrip_cars.json", "只使用同程与携程正常页面及页面实际返回的商品响应；未保存账号、乘机人或驾驶员资料。"),
    "原文编写 / 核验日期": ("2026-12-02（Asia/Shanghai）", "逐项采集时间位于attributes.captured_at，采用带Z的UTC时间；换算北京时间须加8小时。"),
    "extraction_date": ("2026-12-02", "采集、整理及校验日期；酒店及租车查询日期另见下方说明。"),
    "原文SHA-256": ("各来源文件校验值见本目录validation_report.json。", "原攻略摘要不再作为报价依据；原模版文件SHA-256也记录在校验报告。"),
    "source_url解释": ("产品attributes.source_url指向实际访问的平台页面，并移除跟踪参数。", "携程租车为单页应用，链接需结合取还车点、时间、车型及供应商编号重新查询。"),
    "可提取的信息": ("已采集具体航班及舱位、酒店房型与售卖方案、租车车型与费用明细。", "采集报价快照用于待审核导入，不代表库存锁定或销售授权。"),
    "product_code": ("travel.products.product_code；必填varchar(100)，全局唯一、大写、非空、无首尾空格。", "本次分配GZ-前缀内部编码；基于稳定商品条件生成，未查询数据库排除已有冲突。"),
    "active": ("travel.products.active；所有新产品行均为原生Excel布尔值FALSE。", "复核报价、限制及销售授权后再决定是否启用；不改变数据库中的现有产品状态。"),
    "price": ("travel.products.price；numeric(12,2)，金额单位为元，不乘100。", "本次填入明确条件下的观察报价；酒店为1间1晚，航班为所选舱位票价（税费另核），租车为完整24小时总价。"),
    "max_guests": ("travel.hotel_products.max_guests；正整数，取页面标示总入住上限。", "2成人2儿童记4但不代表4成人；成人、儿童分项及年龄待核信息保留在attributes.occupancy_policy。"),
    "已有编码复用": ("导入前将本次内部编码与数据库既有产品身份对照，确认复用或新建策略。", "当前未查询数据库；不能声称已排除已有产品或航班时刻冲突。"),
    "新编码分配": ("本次新分配GZ-FLIGHT-LY-、GZ-HOTEL-LY-、GZ-CAR-CTRIP-编码。", "航班编码含时刻；酒店方案和租车服务条件使用确定性摘要，不按Excel行序编号。"),
    "价格与数据类型": ("金额为Excel数值且非负，显示两位小数；active为布尔FALSE；attributes为可严格解析的JSON对象。", "不以优惠金额、划线价或列表营销日均价代替选定报价；不保证不同账户或日期获得相同价格。"),
    "航班": ("机场码CAN→PEK/SHA/CTU；时间均带+08:00，抵达晚于起飞，航班号加起飞时刻去重。", "HU7816为2026-12-03 21:15起飞，2026-12-04 00:10抵达，已处理跨日。"),
    "本次覆盖": ("5张工作表；前三表列名及顺序与模版完全相同；9航班、23酒店方案、9租车产品。", "酒店为9家独立酒店；酒店和租车按天河、海珠、番禺三区覆盖，航班按3条广州出发航线覆盖。"),
    "报价及附件范围": ("逐条保存平台链接、实际采集时间、价格条件及来源JSON。", "导入前需核对税费、优惠资格、入住组合和租车最终条款；本次未编造供应商结算价格。"),
    "表头与编码": ("固定表头及顺序、41条编码唯一性、必填和varchar长度均已进行本地校验。", "不静默裁剪编码、位置或规格；未检查数据库已有产品编码。"),
    "8. 接口边界": ("本次生成本地Excel文件，未执行实际上传接口或数据库导入。", "已检查文件字段和约束；尚未进行导入器端到端测试。"),
}
for row in old_notes:
    while len(row) < 4:
        row.append("")
    if row[1] in note_updates:
        row[2], row[3] = note_updates[row[1]]
    rows["导入说明"].append(row)
rows["导入说明"].extend([
    ["查询条件", "酒店", "2026-12-03入住，2026-12-04退房；1间1晚，1成人。", "房价可能含新客、会员及限时优惠，完整原文保留于reference_price_text。"],
    ["查询条件", "租车", "2026-12-03 19:00取车，2026-12-04 19:00还车；24小时。", "区域按取还车服务点划分；不把送车服务点误写成门店详细地址。"],
    ["价格复核", "租车示例", "番禺丰田卡罗拉：租金50+基础保障30+手续费16−优惠50=46元。", "日均租金显示0不代表租车免费；价格列填写46.00，押金和油电等费用另核。"],
    ["受限方案", "学生专享", "麗枫酒店无障碍大床房学生报价268元，至多1间且至少提前1天预订。", "产品名和JSON均标明限制；另一个296元方案条件不同，分别编码，不合并。"],
    ["取消规则", "相对日期", "页面出现“今天18:00”按采集当地日期2026-12-02解释；“入住日”按2026-12-03解释。", "“订单确认30分钟内”不能在订单未创建时伪造绝对截止时间。"],
    ["交付边界", "可导入格式与可售状态", "已依据提供的模版和SQL字段约束校验本地文件；没有执行上传接口或数据库写入。", "字段匹配不等于端到端导入已测试；启用前按待补充资料逐项复核。"],
])

def column_name(number):
    result = ""
    while number:
        number, digit = divmod(number - 1, 26)
        result = chr(65 + digit) + result
    return result

styles = ET.fromstring(parts["xl/styles.xml"])
formats = styles.find(Q("cellXfs"))
price_style = len(formats)
new_style = copy.deepcopy(formats[9])
new_style.set("numFmtId", "2")
formats.append(new_style)
formats.set("count", str(len(formats)))
parts["xl/styles.xml"] = ET.tostring(styles, encoding="utf-8")

for sheet_number, (sheet_name, headers) in enumerate(HEADERS.items(), 1):
    key = f"xl/worksheets/sheet{sheet_number}.xml"
    root = ET.fromstring(parts[key])
    data = root.find(Q("sheetData"))
    existing_header = [cell_value(c) for c in data[0]]
    assert existing_header == headers, (sheet_name, existing_header)
    for old_row in list(data)[1:]:
        data.remove(old_row)
    for row_number, values in enumerate(rows[sheet_name], 2):
        assert len(values) == len(headers), sheet_name
        row = ET.SubElement(data, Q("row"), {"r": str(row_number), "ht": "90" if sheet_number <= 3 else "66", "customHeight": "1"})
        for column_number, value in enumerate(values, 1):
            if value is None or value == "":
                continue
            header = headers[column_number - 1]
            style = price_style if header == "price" else (9 if isinstance(value, (int, Decimal)) and not isinstance(value, bool) else 7)
            cell = ET.SubElement(row, Q("c"), {"r": f"{column_name(column_number)}{row_number}", "s": str(style)})
            if isinstance(value, bool):
                cell.set("t", "b")
                ET.SubElement(cell, Q("v")).text = "1" if value else "0"
            elif isinstance(value, (int, Decimal)):
                cell.set("t", "n")
                ET.SubElement(cell, Q("v")).text = str(value)
            else:
                cell.set("t", "inlineStr")
                text = ET.SubElement(ET.SubElement(cell, Q("is")), Q("t"))
                text.text = str(value)
                if str(value).strip() != str(value):
                    text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    extent = f"A1:{column_name(len(headers))}{len(rows[sheet_name]) + 1}"
    root.find(Q("dimension")).set("ref", extent)
    root.find(Q("autoFilter")).set("ref", extent)
    parts[key] = ET.tostring(root, encoding="utf-8")

# 模版原打印区域只到表头，随数据同步扩展原生筛选及打印范围。
workbook_root = ET.fromstring(parts["xl/workbook.xml"])
for defined_name in workbook_root.find(Q("definedNames")):
    if defined_name.get("name") in ["_xlnm._FilterDatabase", "_xlnm.Print_Area"]:
        index = int(defined_name.get("localSheetId"))
        sheet_name = list(HEADERS)[index]
        defined_name.text = f"'{sheet_name}'!$A$1:${column_name(len(HEADERS[sheet_name]))}${len(rows[sheet_name]) + 1}"
parts["xl/workbook.xml"] = ET.tostring(workbook_root, encoding="utf-8")

with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
    for key, value in parts.items():
        package.writestr(key, value)

# 从实际交付文件重新解析，而非只检查内存里的生成结果。
loaded = {}
with zipfile.ZipFile(OUTPUT) as package:
    assert package.testzip() is None
    verified_workbook = ET.fromstring(package.read("xl/workbook.xml"))
    assert [s.get("name") for s in verified_workbook.find(Q("sheets"))] == list(HEADERS)
    for defined_name in verified_workbook.find(Q("definedNames")):
        if defined_name.get("name") in ["_xlnm._FilterDatabase", "_xlnm.Print_Area"]:
            sheet_name = list(HEADERS)[int(defined_name.get("localSheetId"))]
            assert defined_name.text.endswith(f"${len(rows[sheet_name]) + 1}")
    for key in package.namelist():
        if key.endswith(".xml") or key.endswith(".rels"):
            ET.fromstring(package.read(key))
    for index, (name, headers) in enumerate(HEADERS.items(), 1):
        root = ET.fromstring(package.read(f"xl/worksheets/sheet{index}.xml"))
        sheet_rows = root.find(Q("sheetData"))
        assert [cell_value(c) for c in sheet_rows[0]] == headers
        loaded[name] = []
        for row in list(sheet_rows)[1:]:
            cells = {re.sub(r"\d", "", c.get("r")): cell_value(c) for c in row}
            loaded[name].append({header: cells.get(column_name(i), "") for i, header in enumerate(headers, 1)})
        assert root.find(Q("autoFilter")).get("ref") == root.find(Q("dimension")).get("ref")
        assert root.find(Q("sheetViews")).find(Q("sheetView")).find(Q("pane")).get("state") == "frozen"

codes = set()
flight_keys = set()
district_rows = {}
for sheet in ["flight_products", "hotel_products", "car_products"]:
    counts = Counter()
    for row in loaded[sheet]:
        code = row["product_code"]
        assert code and code.strip() == code and code.upper() == code and len(code) <= 100 and code not in codes
        codes.add(code)
        assert row["product_type"] == sheet.split("_")[0]
        assert row["name"].strip() and len(row["name"]) <= 200
        assert isinstance(row["price"], Decimal) and row["price"].is_finite() and Decimal("0") <= row["price"] <= Decimal("9999999999.99")
        assert row["price"] == row["price"].quantize(Decimal("0.01"))
        assert row["active"] is False
        attributes = json.loads(row["attributes"])
        assert isinstance(attributes, dict) and attributes["review_status"] == "pending_review"
        assert attributes["source_platform"] in ["同程旅行", "携程"]
        assert len(row["attributes"]) < 32767
        assert not any(token in row["attributes"] for token in ["_fxpcqlniredt", "x-traceID", "queryCommonPassenger"])
        if sheet == "flight_products":
            for key in ["departure_airport", "arrival_airport"]:
                assert re.fullmatch(r"[A-Z]{3}", row[key])
            assert row["departure_airport"] != row["arrival_airport"]
            start, end = (datetime.fromisoformat(row[key]) for key in ["scheduled_departure", "scheduled_arrival"])
            assert start.utcoffset() is not None and end > start
            unique = row["flight_no"], row["scheduled_departure"]
            assert unique not in flight_keys
            flight_keys.add(unique)
        else:
            assert row["location"].strip() and len(row["location"]) <= 200
            counts[attributes["district"]] += 1
            if sheet == "hotel_products":
                assert 0 < row["max_guests"] == int(row["max_guests"])
                assert 0 < len(row["room_type"]) <= 100
                assert datetime.fromisoformat(row["checkout_date"]) > datetime.fromisoformat(row["checkin_date"])
            else:
                assert 0 < len(row["vehicle_class"]) <= 100
                assert 0 < row["seat_count"] == int(row["seat_count"])
                fee_map = {f["code"]: Decimal(str(f["amount"])) for f in attributes["fees"]}
                assert fee_map["CAR_RENTAL_FEE"] - fee_map.get("DISCOUNT", 0) == fee_map["10001"] == row["price"]
                assert datetime.fromisoformat(attributes["return_at"]) - datetime.fromisoformat(attributes["pickup_at"]) == timedelta(hours=24)
    district_rows[sheet] = dict(counts)
for row in loaded["待补充资料"]:
    assert isinstance(json.loads(row["known_data"]), dict)
assert len(codes) == 41
assert all(len(value) >= 3 for value in hotel_count.values()) and len(hotel_count) >= 3
assert all(value >= 3 for value in district_rows["car_products"].values()) and len(district_rows["car_products"]) >= 3
assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == original_digest
assert "深圳" not in "".join(str(x) for sheet_rows in loaded.values() for x in sheet_rows)

report = {
    "output_file": str(OUTPUT), "template_sha256": original_digest,
    "output_sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
    "sheet_rows_excluding_headers": {name: len(values) for name, values in loaded.items()},
    "hotel_distinct_properties_by_district": {district: len(ids) for district, ids in hotel_count.items()},
    "product_rows_by_district": district_rows,
    "flight_routes": dict(Counter(row["arrival_airport"] for row in loaded["flight_products"])),
    "all_products_inactive": True, "product_count": len(codes),
    "source_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted((BASE / "sources").glob("*.json"))},
    "checks_passed": ["原模版文件未改动", "五张表名和列顺序与原模版一致", "工作簿ZIP与所有XML解析通过", "产品编码全文件唯一且大写", "原生Excel金额及布尔类型", "JSON对象与必填长度校验", "航班机场码、时区和跨日到达校验", "酒店日期及入住限制保留", "租车同一报价费用勾稽", "各区至少3家酒店和3种车型", "未残留深圳旧说明", "未保存账号或乘客资料"],
    "not_verified": ["实际上传接口及数据库导入", "数据库现有产品冲突", "库存及最终订单核价", "销售授权", "优惠资格", "航班税费包含范围", "儿童年龄与加床规则", "全部租车供应商地址、押金及取消截止时间"],
}
(BASE / "validation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

readme = f"""# 广州产品导入资料\n\n采集日期：2026-12-02（北京时间）。来源仅为同程与携程。\n\n- 航班：9条，广州出发至北京首都、上海虹桥、成都双流，各3个航班。\n- 酒店：23条房型及售卖方案，9家不同酒店，天河、海珠、番禺各3家。\n- 租车：9条，天河、海珠、番禺各3款不同车型。\n- 合计41条，全部为Excel布尔值FALSE，状态pending_review。\n\n酒店查询为2026-12-03入住、2026-12-04退房，1间1晚1成人。租车查询为2026-12-03 19:00至2026-12-04 19:00。航班出发日为2026-12-03；HU7816次日抵达。\n\n价格是采集时的零售报价快照：酒店可能含新客、会员等条件；1条学生专享已明确标注；航班税费及服务费范围待核；租车填写同一供应商完整费用总价而非营销日均价，押金及油电等另核。\n\n酒店max_guests保存页面成人加儿童的总人数，不能把儿童名额当作成人名额。具体分项限制见attributes.occupancy_policy；启用前应确保系统支持该规则。租车区域按取还车服务点归类，不代表门店所在地。\n\n原模版五张表及产品列顺序保持一致；额外信息全部进入attributes，不新增导入列。已进行本地字段和文件校验，报告见validation_report.json；尚未执行上传接口、预订、支付或数据库写入。\n\n本目录sources为脱敏后的来源记录。build_guangzhou.py可以依据这些记录重新生成工作簿，不会重新联网采集。\n"""
(BASE / "采集说明.md").write_text(readme, encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
