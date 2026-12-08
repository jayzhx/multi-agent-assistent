import test from "node:test";
import assert from "node:assert/strict";
import { auditDateRange, auditRangeError, auditTime, auditRow } from "../lib/audit.ts";

test("审计日期范围按北京时间计算，最近七天包含当天且不受浏览器时区影响", () => {
  const now = new Date("2026-12-06T16:15:00Z");
  assert.deepEqual(auditDateRange(7, now), { date_from: "2026-12-01", date_to: "2026-12-07" });
  assert.deepEqual(auditDateRange(1, now), { date_from: "2026-12-07", date_to: "2026-12-07" });
  assert.deepEqual(auditDateRange(30, now), { date_from: "2026-11-08", date_to: "2026-12-07" });
  assert.deepEqual(auditDateRange(null, now), { date_from: "", date_to: "" });
});

test("审计筛选允许单侧日期，拒绝颠倒的起止日期", () => {
  assert.equal(auditRangeError({ date_from: "2026-12-08", date_to: "2026-12-07" }), "开始日期不能晚于结束日期。");
  assert.equal(auditRangeError({ date_from: "2026-12-07", date_to: "2026-12-07" }), "");
  assert.equal(auditRangeError({ date_from: "", date_to: "2026-12-07" }), "");
});

test("操作时间精确到秒，并统一转换为北京时间", () => {
  assert.equal(auditTime("2026-12-06T16:13:05Z"), "2026/12/07 00:13:05");
  assert.equal(auditTime("2026-12-07T16:13:05+08:00"), "2026/12/07 16:13:05");
});

test("操作列表显示中文业务含义，并保留操作者和对象标识", () => {
  const row = auditRow({ id: 1, actor_id: 7, actor_name: "管理员", action: "create", target_type: "settings",
    target_id: "model-default", title: "create", created_time: "2026-12-07T08:13:05Z", result: "success" });
  assert.equal(row.module_label, "系统配置");
  assert.equal(row.operation_label, "创建");
  assert.equal(row.actor_label, "管理员（ID: 7）");
  assert.equal(row.time_label, "2026/12/07 16:13:05");
  assert.equal(row.target_id, "model-default");
  assert.equal(auditRow({ id: 2, actor_id: 99 }).actor_label, "已删除用户（ID: 99）");
  assert.equal(auditRow({ id: 3 }).actor_label, "系统");
});

test("对话列表显示本轮关联助手，工具调用保留具体工具名称", () => {
  const chat = auditRow({ id: 1, action: "chat", title: "与助手对话", details: { assistant_ids: ["primary_assistant", "book_hotel"] } });
  assert.equal(chat.assistant_label, "主助手 → 酒店助手");
  assert.equal(chat.operation_label, "与助手对话 · 主助手 → 酒店助手");
  const tool = auditRow({ id: 2, action: "invoke_tool", title: "执行业务工具", target_id: "search_hotels", details: { agent_id: "book_hotel" } });
  assert.equal(tool.operation_label, "执行业务工具 · search_hotels");
  assert.equal(tool.assistant_label, "酒店助手");
  assert.equal(auditRow({ id: 3, action: "invoke_assistant", target_type: "assistant_calls" }).module_label, "助手调用");
});
