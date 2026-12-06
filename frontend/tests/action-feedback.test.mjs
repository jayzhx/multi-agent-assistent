import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

function renderFeedback(result) {
  const componentUrl = new URL("../features/actions/actions-page.tsx", import.meta.url);
  const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const components = {};
  const requireComponent = createRequire(componentUrl);
  runInNewContext(compiled, {
    exports: components,
    require: name => ({
      "../chat/workspace-provider": { useWorkspace: () => ({ result, error: "", loading: false, pending: null, pendingReady: true }) },
      "../../components/ui": { Notice: ({ children }) => createElement("aside", null, children), EmptyState: () => null, Spinner: () => null },
      "./pending-card": { PendingCard: () => null },
    }[name] ?? requireComponent(name)),
  });
  return renderToStaticMarkup(createElement(components.ActionsPage));
}

test("操作反馈去除加粗星号和指定说明，保留订单号、状态与后续提醒", () => {
  const html = renderFeedback("火车票的预订已经提交并创建成功 🎉 - **订单号**：ORD-TEST-001 - **状态**：订单已确认，**尚未出票** 说明：这是本地模拟订单记录，不代表真实锁票或出票。请以实际出票结果为准，乘车时记得携带本人有效身份证件。");
  assert.doesNotMatch(html, /\*\*|尚未出票|本地模拟订单记录|不代表真实锁票/);
  assert.match(html, /订单号：ORD-TEST-001/);
  assert.match(html, /状态：订单已确认/);
  assert.match(html, /请以实际出票结果为准/);
  assert.match(html, /携带本人有效身份证件/);
  assert.match(html, /href="\/orders"/);
});

test("分段反馈只移除指定说明，保留日期、金额和正常订单内容", () => {
  const html = renderFeedback("**订单号**：ORD-TEST-002\n**金额**：376.50 元\n**状态**：订单已确认，尚未出票\n说明：这是本地模拟订单记录，不代表真实锁票、锁房、付款或出票。\n乘车日期：2026/12/13 07:43\n请提前到站。");
  assert.doesNotMatch(html, /\*\*|尚未出票|这是本地模拟订单记录|不代表真实锁票|锁房、付款/);
  assert.match(html, /376.50 元/);
  assert.match(html, /2026\/12\/13 07:43/);
  assert.match(html, /请提前到站/);
});

test("失败反馈和普通单星号保持原文，没有反馈时不显示提示框", () => {
  const html = renderFeedback("操作失败：库存不足，请重试。计算方式为 2 * 3。");
  assert.match(html, /操作失败：库存不足，请重试。计算方式为 2 \* 3。/);
  assert.doesNotMatch(renderFeedback(""), /操作处理反馈/);
});
