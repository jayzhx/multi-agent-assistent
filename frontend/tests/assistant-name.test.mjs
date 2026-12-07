import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

function renderName(running) {
  const componentUrl = new URL("../features/chat/assistant-name.tsx", import.meta.url);
  assert.ok(existsSync(componentUrl), "助手名称应能根据运行状态显示逐字动效");
  const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
    compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
  }).outputText;
  const components = {};
  runInNewContext(compiled, { exports: components, require: createRequire(componentUrl) });
  return renderToStaticMarkup(createElement(components.AssistantName, { running }));
}

test("运行时四个字依次跳动，辅助技术仍读作完整的出行助手", () => {
  const html = renderName(true);
  assert.match(html, /class="message-author assistant-name is-running"/);
  assert.equal((html.match(/class="assistant-name-letter"/g) ?? []).length, 4);
  assert.deepEqual([...html.matchAll(/animation-delay:(\d+)ms/g)].map(match => Number(match[1])), [0, 120, 240, 360]);
  assert.match(html, /class="sr-only">出行助手<\/span>/);
  assert.match(html, /aria-hidden="true"/);
});

test("完成后的消息和历史消息默认保持静止", () => {
  for (const running of [false, undefined]) {
    const html = renderName(running);
    assert.doesNotMatch(html, /is-running/);
    assert.match(html, /出行助手/);
  }
});
