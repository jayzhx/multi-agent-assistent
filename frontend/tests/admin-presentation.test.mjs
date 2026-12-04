import test from "node:test";
import assert from "node:assert/strict";
import * as presentation from "../features/admin/admin-presentation.ts";

test("管理状态保留文字，并为不同状态提供明确的语义色", () => {
  for (const value of [true, "active", "connected", "completed", "success"]) {
    assert.equal(presentation.adminStatus(value).tone, "success");
  }
  assert.deepEqual(presentation.adminStatus("active"), { label: "已启用", tone: "success" });
  assert.deepEqual(presentation.adminStatus(false), { label: "已停用", tone: "neutral" });
  assert.deepEqual(presentation.adminStatus("processing"), { label: "处理中", tone: "warning" });
  assert.deepEqual(presentation.adminStatus("failed"), { label: "失败", tone: "danger" });
});

test("未识别的管理状态原样显示，不被误判为连接正常", () => {
  assert.deepEqual(presentation.adminStatus("partially_ready"), { label: "partially_ready", tone: "neutral" });
  assert.deepEqual(presentation.adminStatus(null), { label: "—", tone: "neutral" });
  assert.deepEqual(presentation.adminStatus(undefined), { label: "—", tone: "neutral" });
});
