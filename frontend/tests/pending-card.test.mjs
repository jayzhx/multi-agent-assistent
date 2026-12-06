import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import * as format from "../lib/format.ts";
import * as dates from "../lib/approval-dates.ts";

test("历史高铁审批显示票种、北京时间和清晰的金额层级", () => {
  const componentUrl = new URL("../features/actions/pending-card.tsx", import.meta.url);
  const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const components = {};
  const requireComponent = createRequire(componentUrl);
  runInNewContext(compiled, {
    exports: components,
    require: name => ({
      "../chat/workspace-provider": { useWorkspace: () => ({
        pending: { request_id: "old-request", approval_details: [{
          action_type: "book_train", title: "火车模拟预订", fields: [
            { label: "订单性质", value: "本地模拟订单，不代表付款、锁票、锁房或出票" },
            { label: "查询时间", value: "2026-12-06T08:29:19.992435+00:00" },
            { label: "出发", value: "2026-12-13T07:43:00+08:00" },
            { label: "单价（酒店为每间每晚均价）", value: "人民币 376.50 元" },
            { label: "总额", value: "人民币 753.00 元" },
          ],
        }] }, approvalsEnabled: true, busy: false,
      }) },
      "../../components/ui": { Dialog: () => null, Notice: ({ children }) => children, Spinner: () => null },
      "../../lib/format": format,
      "../../lib/approval-dates": dates,
    }[name] ?? requireComponent(name)),
  });
  const html = renderToStaticMarkup(createElement(components.PendingCard));
  assert.match(html, /高铁票预订/);
  assert.match(html, /<dd>高铁票<\/dd>/);
  assert.match(html, /2026\/12\/06 16:29/);
  assert.match(html, /2026\/12\/13 07:43/);
  assert.match(html, /单价（每人）/);
  assert.match(html, /approval-field-total/);
  assert.doesNotMatch(html, /模拟|酒店为每间每晚均价|>2026-12-13T/);
});
