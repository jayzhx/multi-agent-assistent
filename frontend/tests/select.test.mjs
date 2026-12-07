import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

function renderSelect(props, options) {
  const componentUrl = new URL("../components/select.tsx", import.meta.url);
  assert.ok(existsSync(componentUrl), "所有下拉应共用支持自定义面板的选择组件");
  const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const components = {};
  runInNewContext(compiled, { exports: components, require: createRequire(componentUrl) });
  return renderToStaticMarkup(createElement(components.Select, props,
    options.map(([value, label, disabled]) => createElement("option", { key: value, value, disabled }, label))));
}

test("选择器保留真实表单字段与已选值，同时提供具名组合框", () => {
  const html = renderSelect({ id: "order-status", name: "status", value: "3", "aria-label": "订单状态" },
    [["", "全部状态"], ["1", "待审批"], ["3", "已确认"]]);
  assert.match(html, /role="combobox"/);
  assert.match(html, /aria-label="订单状态"/);
  assert.match(html, /<select[^>]*name="status"/);
  assert.match(html, /<option value="3" selected="">已确认<\/option>/);
  assert.match(html, /aria-expanded="false"/);
});

test("必填目的地保留空占位值，禁用与错误描述传递到交互控件", () => {
  const html = renderSelect({ id: "destination", required: true, disabled: true, value: "",
    "aria-invalid": true, "aria-describedby": "destination-error", "aria-label": "目的地" },
    [["", "请选择目的地城市", true], ["广州", "广州"], ["深圳", "深圳"]]);
  assert.match(html, /<input[^>]*disabled=""/);
  assert.match(html, /aria-invalid="true"/);
  assert.match(html, /aria-describedby="destination-error"/);
  assert.match(html, /请选择目的地城市/);
  assert.match(html, /<select[^>]*required=""/);
  assert.match(html, /<option value="" disabled="" selected="">/);
});

test("全部筛选的空值保持可选，未受控表单保留初始默认值", () => {
  const html = renderSelect({ name: "transport", defaultValue: "sse" },
    [["", "请选择"], ["streamable_http", "Streamable HTTP"], ["sse", "HTTP + SSE"]]);
  assert.match(html, /<option value="sse" selected="">HTTP \+ SSE<\/option>/);
  assert.match(html, />HTTP \+ SSE</);
  const empty = renderSelect({ name: "type", value: "" }, [["", "全部类型"], ["hotel", "酒店"]]);
  assert.match(empty, /<option value="" selected="">全部类型<\/option>/);
});

test("下拉采用 Ant Design，仍可提交原有表单字段", () => {
  const html = renderSelect({ name: "city", defaultValue: "深圳", filterable: true, "aria-label": "目的地" },
    [["", "请选择城市", true], ["深圳", "深圳"], ["广州", "广州"]]);
  assert.match(html, /ant-select/);
  assert.match(html, /name="city"/);
  assert.match(html, /<option value="深圳" selected="">深圳<\/option>/);
});
