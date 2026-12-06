import test from "node:test";
import assert from "node:assert/strict";
import * as format from "../lib/format.ts";

test("日期时间始终使用北京时间，跨日和午夜显示正确", () => {
  const originalTimezone = process.env.TZ;
  try {
    process.env.TZ = "America/New_York";
    assert.equal(format.dateTime("2026-12-06T23:23:45Z"), "2026/12/07 07:23");
    assert.equal(format.dateTime("2026-12-07T00:00:00+08:00"), "2026/12/07 00:00");
  } finally {
    if (originalTimezone === undefined) delete process.env.TZ;
    else process.env.TZ = originalTimezone;
  }
});

test("订单金额直接使用元，不再除以一百", () => {
  assert.equal(format.money(1280.5), "¥1,280.50");
  assert.equal(format.money(0), "¥0.00");
});

test("订单数字状态使用数据库定义的五种状态", () => {
  assert.deepEqual([1, 2, 3, 4, 5].map(format.statusLabel), ["待审批", "预订中", "已确认", "已取消", "处理失败"]);
  assert.equal(format.statusLabel(99), "未知状态");
  assert.equal(format.statusLabel("approved"), "已批准");
});

test("管理列表区分账号状态、订单状态和单一角色", () => {
  assert.equal(typeof format.adminCellLabel, "function");
  assert.equal(format.adminCellLabel({ username: "test", status: 1 }, "status"), "已启用");
  assert.equal(format.adminCellLabel({ username: "test", status: 2 }, "status"), "已停用");
  assert.equal(format.adminCellLabel({ order_type: "hotel", status: 1 }, "status"), "待审批");
  assert.equal(format.adminCellLabel({ username: "test", roles: 1 }, "roles"), "管理员");
  assert.equal(format.adminCellLabel({ username: "test", roles: 2 }, "roles"), "普通用户");
  assert.equal(format.adminCellLabel({ status: "active" }, "status"), "active");
});

test("航班详情从扁平业务记录读取，确认状态不推断已出票", () => {
  assert.equal(typeof format.orderDetailRows, "function");
  const rows = format.orderDetailRows({ order_type: "flight", status: 3, detail: {
    flight_no: "CA1234", departure_airport: "PEK", arrival_airport: "SHA",
    passenger_name: "张三", passenger_phone: "13800000000", passenger_no: "P001", seat_no: "12A", ticket_status: null,
  } });
  assert.ok(rows.some(([label, value]) => label === "航班号" && value === "CA1234"));
  assert.ok(rows.some(([label, value]) => label === "乘机人" && value === "张三"));
  assert.ok(rows.some(([label, value]) => label === "票务状态" && value === "暂未提供"));
  assert.equal(rows.some(([, value]) => value === "已出票"), false);
});

test("酒店和租车明细显示新库数量与联系人字段", () => {
  assert.equal(typeof format.orderDetailRows, "function");
  const hotelRows = format.orderDetailRows({ order_type: "hotel", detail: { room_count: 2, adult_count: 3, child_count: 1, guest_names: ["张三", "李四"], special_requests: "无烟房" } });
  assert.ok(hotelRows.some(([label, value]) => label === "房间数" && value === "2"));
  assert.ok(hotelRows.some(([label, value]) => label === "入住人" && value === "张三、李四"));
  const carRows = format.orderDetailRows({ order_type: "car", detail: { driver_name: "张三", driver_phone: "13800000000", day_counts: 3 } });
  assert.ok(carRows.some(([label, value]) => label === "驾驶人电话" && value === "13800000000"));
  assert.ok(carRows.some(([label, value]) => label === "租用天数" && value === "3"));
});

test("火车详情和新航班详情显示名单、票种及明确的模拟订单标记", () => {
  assert.equal(format.orderTypeLabels.train, "高铁火车");
  const train = new Map(format.orderDetailRows({
    order_type: "train", booking_snapshot: { source: "meituan", is_simulated: true },
    detail: { train_no: "G1", departure_station: "北京南", arrival_station: "上海虹桥", seat_type: "二等座",
      passengers: ["张三", "李四"], unit_price: "500.00" },
  }));
  assert.equal(train.get("车次"), "G1");
  assert.equal(train.get("座席"), "二等座");
  assert.equal(train.get("乘车人"), "张三、李四");
  assert.equal(train.get("单价"), "¥500.00");
  assert.equal(train.get("预订方式"), "本地模拟订单");
  const flight = new Map(format.orderDetailRows({ order_type: "flight", detail: {
    cabin_class: "经济舱", passengers: ["张三", "李四"], unit_price: 800,
  } }));
  assert.equal(flight.get("舱位"), "经济舱");
  assert.equal(flight.get("乘机人"), "张三、李四");
});
