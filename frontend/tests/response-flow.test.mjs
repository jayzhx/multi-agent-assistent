import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

// 直接渲染真实组件，验证实时步骤和历史步骤共用的展示逻辑。
const componentUrl = new URL("../features/chat/response-flow.tsx", import.meta.url);
const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
  compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
}).outputText;
const componentExports = {};
runInNewContext(compiled, { exports: componentExports, require: createRequire(componentUrl) });

function renderFlow(steps, props = {}) {
  return renderToStaticMarkup(createElement(componentExports.ResponseFlow, { steps, ...props }));
}

test("多次查询只展示一条同名步骤，不再显示处理步骤计数", () => {
  const html = renderFlow([
    { id: "assistant-1", title: "酒店助手处理", status: "completed" },
    { id: "query-1", title: "查询酒店", status: "completed" },
    { id: "assistant-2", title: "酒店助手处理", status: "completed" },
    { id: "query-2", title: "查询酒店", status: "completed" },
    { id: "assistant-3", title: "酒店助手处理", status: "completed" },
    { id: "knowledge-1", title: "检索知识库", status: "completed" },
  ]);
  assert.equal((html.match(/<li /g) ?? []).length, 3);
  assert.equal((html.match(/<span>酒店助手处理<\/span>/g) ?? []).length, 1);
  assert.equal((html.match(/<span>查询酒店<\/span>/g) ?? []).length, 1);
  assert.doesNotMatch(html, /已完成 \d+ 个处理步骤/);
});

test("重复步骤采用最近一次调用的状态，不保留旧的进行中状态", () => {
  const html = renderFlow([
    { id: "query-1", title: "查询酒店", status: "running" },
    { id: "query-2", title: "查询酒店", status: "completed" },
  ]);
  assert.equal((html.match(/<li /g) ?? []).length, 1);
  assert.match(html, /class="flow-step completed"/);
  assert.doesNotMatch(html, /class="flow-step running"/);
});

test("同名步骤再次执行时仍实时显示进行中状态", () => {
  const html = renderFlow([
    { id: "query-1", title: "查询酒店", status: "completed" },
    { id: "query-2", title: "查询酒店", status: "running" },
  ], { streaming: true });
  assert.equal((html.match(/<li /g) ?? []).length, 1);
  assert.match(html, /class="flow-step running"/);
  assert.match(html, /role="status">查询酒店<\/span>/);
});

test("合并后保留最近的失败和待确认状态", () => {
  const html = renderFlow([
    { id: "query-1", title: "查询酒店", status: "completed" },
    { id: "approval-1", title: "等待你确认敏感操作", status: "completed" },
    { id: "query-2", title: "查询酒店", status: "failed" },
    { id: "approval-2", title: "等待你确认敏感操作", status: "waiting" },
  ]);
  assert.equal((html.match(/<li /g) ?? []).length, 2);
  assert.match(html, /class="flow-step failed"/);
  assert.match(html, /class="flow-step waiting"/);
  assert.match(html, /role="status">等待你确认敏感操作<\/span>/);
});

test("不同步骤保持首次出现的顺序，原始调用记录不被修改", () => {
  const steps = [
    { id: "assistant-1", title: "酒店助手处理", status: "completed" },
    { id: "query-1", title: "查询酒店", status: "completed" },
    { id: "assistant-2", title: "酒店助手处理", status: "running" },
    { id: "knowledge-1", title: "检索知识库", status: "completed" },
  ];
  const original = structuredClone(steps);
  const html = renderFlow(steps);
  assert.ok(html.indexOf("<span>酒店助手处理</span>") < html.indexOf("<span>查询酒店</span>"));
  assert.ok(html.indexOf("<span>查询酒店</span>") < html.indexOf("<span>检索知识库</span>"));
  assert.deepEqual(steps, original);
});

test("处理完成后保留实际耗时，秒数达到一分钟时换算为分钟和秒", () => {
  for (const [duration, expected] of [[0, "0s"], [1000, "1s"], [59000, "59s"], [60000, "1min0s"], [62000, "1min2s"]]) {
    const html = renderFlow([], { startedAt: 100000, completedAt: 100000 + duration });
    assert.equal(html.match(/<span\b[^>]*role="timer"[^>]*>([^<]*)<\/span>/)?.[1], expected);
  }
});

test("回复中断时仍显示已用时间，历史回复没有时间信息时不编造耗时", () => {
  const failed = renderFlow([], { failed: true, startedAt: 100000, completedAt: 105000 });
  assert.match(failed, /耗时 5s/);
  assert.doesNotMatch(renderFlow([]), /耗时/);
});

test("耗时紧跟流程标题并显示右箭头，状态说明移入展开内容", () => {
  const html = renderFlow([{ id: "query", title: "查询酒店", status: "running" }], {
    streaming: true, startedAt: 100000, completedAt: 162000,
  });
  const header = html.match(/<summary>([\s\S]*?)<\/summary>/)?.[1] ?? "";
  assert.equal(header.replace(/<[^>]+>/g, ""), "正在处理1min2s");
  assert.match(header, /lucide-chevron-right/);
  assert.ok(header.indexOf('role="timer"') < header.indexOf("lucide-chevron-right"));
  assert.doesNotMatch(header, /查询酒店/);
  assert.match(html, /role="status">查询酒店<\/span>/);
});
