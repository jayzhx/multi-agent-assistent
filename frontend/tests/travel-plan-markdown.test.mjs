import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import * as format from "../lib/format.ts";
import * as routes from "../features/route-planning/route-data.ts";

const moduleUrl = new URL("../features/travel-planning/travel-plan-markdown.ts", import.meta.url);
function exporter() {
  const compiled = ts.transpileModule(readFileSync(moduleUrl, "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2017, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const exports = {};
  const requireModule = createRequire(moduleUrl);
  runInNewContext(compiled, { exports, require: name => ({
    "../../lib/format": format,
    "../route-planning/route-data": routes,
  }[name] ?? requireModule(name)), setTimeout });
  return exports;
}

const park = { id: "P1", name: "莲花山公园", address: "深圳市福田区红荔路", city: "深圳", location: [114.05, 22.55] };
const museum = { ...park, id: "P2", name: "深圳博物馆", address: "深圳市福田区市民中心" };
const saved = {
  id: 8, created_time: "2026-12-06T14:46:00Z",
  plan: {
    request: { origin: "长沙", destination: "深圳", days: 2, traveler_count: 2, budget: 2000 },
    title: "深圳两日休闲游", summary: "公园与城市文化之旅。", transport: "长沙南出发，乘高铁前往深圳北。",
    transport_options: [{ mode: "high_speed_rail", recommended: true, advice: "优先选择高铁。" }, { mode: "flight", recommended: false, advice: "也可查询航班。" }],
    days: [{ day: 1, title: "公园漫步", stops: [{ place: park, visit_minutes: 90, note: "登高欣赏城市景观。" }, { place: museum, visit_minutes: 120, note: "参观常设展。" }],
      legs: [{ origin: park, destination: museum, mode: "walking", status: "ready", message: "", route: {
        id: "R1", label: "步行路线", distance: 1200, duration: 900, cost: 0, walking_distance: 1200, transfer_count: null,
        steps: [{ instruction: "沿红荔路向东步行。", distance: 1200, duration: 900, type: "walking", line_name: null, stops: null }], segments: [],
      } }], dining: "品尝粤菜。", lodging: "入住福田区酒店。",
    }, { day: 2, title: "城市探索", stops: [{ place: museum, visit_minutes: 60, note: "体验城市生活。" }], legs: [], dining: "尝试本地早茶。", lodging: "当天返程，无需住宿。" }],
    budget: { intercity: 800, local_transport: 100, lodging: 300, dining: 200, tickets: 100, reserve: 100, total: 1600, per_person: 800, over_budget: 0 },
    tips: ["提前预约博物馆。"], sources: ["深圳城市攻略"],
  },
};

test("Markdown 导出完整保存快照，包含后续天数、路线步骤和预算", () => {
  const { travelPlanMarkdown } = exporter();
  const before = structuredClone(saved);
  const markdown = travelPlanMarkdown(saved);
  for (const content of [
    "# 深圳两日休闲游", "2026/12/06 22:46", "长沙 → 深圳", "2 天", "2 人", "¥2,000.00",
    "公园与城市文化之旅。", "长沙南出发，乘高铁前往深圳北。", "高铁建议（优先推荐）", "也可查询航班。",
    "第 1 天 · 公园漫步", "第 2 天 · 城市探索", "莲花山公园", "深圳市福田区红荔路", "90 分钟",
    "登高欣赏城市景观。", "莲花山公园 → 深圳博物馆", "步行 · 1.2 公里 · 15 分钟", "沿红荔路向东步行。",
    "品尝粤菜。", "入住福田区酒店。", "当天返程，无需住宿。", "| 往返交通 | ¥800.00 |",
    "| 预计合计 | ¥1,600.00 |", "提前预约博物馆。", "深圳城市攻略", "高德地图",
  ]) assert.ok(markdown.includes(content), `缺少导出内容：${content}`);
  assert.deepEqual(saved, before);
});

test("旧方案缺少交通选项、路线不可用和超预算时仍能准确导出", () => {
  const { travelPlanMarkdown } = exporter();
  const snapshot = structuredClone(saved);
  delete snapshot.plan.transport_options;
  snapshot.plan.days[0].legs[0].route = null;
  snapshot.plan.days[0].legs[0].status = "unavailable";
  snapshot.plan.days[0].legs[0].message = "暂无可用路线，请现场核对。";
  snapshot.plan.budget.over_budget = 123.45;
  snapshot.plan.tips = [];
  snapshot.plan.sources = [];
  const markdown = travelPlanMarkdown(snapshot);
  assert.ok(markdown.includes("暂无可用路线，请现场核对。"));
  assert.ok(markdown.includes("预计超出预算 ¥123.45"));
  assert.ok(markdown.includes("第 2 天 · 城市探索"));
  assert.doesNotMatch(markdown, /undefined|NaN|\[object Object\]|1\.2 公里/);
});

test("方案标题含 Markdown 或文件名特殊字符时保留文字并生成合法 md 文件名", () => {
  const { travelPlanMarkdown, travelPlanFilename } = exporter();
  const snapshot = structuredClone(saved);
  snapshot.plan.title = "深圳 [亲子] *旅行* <攻略>";
  assert.ok(travelPlanMarkdown(snapshot).startsWith("# 深圳 \\[亲子\\] \\*旅行\\* \\<攻略\\>\n"));
  assert.match(travelPlanFilename('深圳/广州：两日游?<>:"\\|*\n'), /^深圳-广州：两日游-+\.md$/);
  assert.equal(travelPlanFilename(" . "), "旅行方案.md");
  assert.equal(travelPlanFilename("CON"), "行程-CON.md");
  assert.equal(travelPlanFilename("深圳两日休闲游"), "深圳两日休闲游.md");
});
