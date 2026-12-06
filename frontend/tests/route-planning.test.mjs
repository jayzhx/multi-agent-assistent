import test from "node:test";
import assert from "node:assert/strict";
import { displayDistance, displayDuration, displayCost, routeModes } from "../features/route-planning/route-data.ts";

test("路线距离以米和公里展示，并保留短途精度", () => {
  assert.equal(displayDistance(0), "0 米");
  assert.equal(displayDistance(876), "876 米");
  assert.equal(displayDistance(1500), "1.5 公里");
  assert.equal(displayDistance(9979), "10 公里");
});

test("预计耗时向上取整，跨小时和跨天保持可读", () => {
  assert.equal(displayDuration(30), "不足 1 分钟");
  assert.equal(displayDuration(1361), "23 分钟");
  assert.equal(displayDuration(3600), "1 小时");
  assert.equal(displayDuration(3661), "1 小时 2 分钟");
  assert.equal(displayDuration(90000), "1 天 1 小时");
});

test("费用缺失不伪造为免费，实际零费用保留", () => {
  assert.equal(displayCost(null), "暂无费用信息");
  assert.equal(displayCost(0), "¥0.00");
  assert.equal(displayCost(3.5), "¥3.50");
});

test("无效的服务端数值不会显示 NaN 或负数", () => {
  for (const value of [NaN, Infinity, -1, null]) {
    assert.equal(displayDistance(value), "--");
    assert.equal(displayDuration(value), "--");
  }
});

test("四种出行方式与后端契约一致", () => {
  assert.deepEqual(routeModes.map(mode => mode.value), ["driving", "transit", "walking", "bicycling"]);
});
