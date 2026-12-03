import test from "node:test";
import assert from "node:assert/strict";
import { runInNewContext } from "node:vm";
import { applyTheme, restoreTheme } from "../lib/theme.ts";

function browserState(savedTheme) {
  const values = new Map(savedTheme === undefined ? [] : [["travelflow-theme", savedTheme]]);
  return {
    document: { documentElement: { dataset: {} } },
    localStorage: {
      getItem: key => values.get(key) ?? null,
      setItem: (key, value) => values.set(key, value),
    },
  };
}

test("页面初始化在首次绘制前恢复已保存的深色主题", () => {
  const browser = browserState("dark");
  runInNewContext(`(${restoreTheme.toString()})();`, browser);
  assert.equal(browser.document.documentElement.dataset.theme, "dark");
});

test("首次使用和无效偏好沿用现有浅色主题", () => {
  for (const savedTheme of [undefined, "light", "invalid"]) {
    const browser = browserState(savedTheme);
    runInNewContext(`(${restoreTheme.toString()})();`, browser);
    assert.equal(browser.document.documentElement.dataset.theme, "light");
  }
});

test("切换主题同时更新页面和持久化偏好", () => {
  const browser = browserState("light");
  runInNewContext(`(${applyTheme.toString()})("dark");`, browser);
  assert.equal(browser.document.documentElement.dataset.theme, "dark");
  assert.equal(browser.localStorage.getItem("travelflow-theme"), "dark");
  runInNewContext(`(${applyTheme.toString()})("light");`, browser);
  assert.equal(browser.document.documentElement.dataset.theme, "light");
  assert.equal(browser.localStorage.getItem("travelflow-theme"), "light");
});

test("浏览器限制本地存储时仍可正常切换主题", () => {
  const browser = {
    document: { documentElement: { dataset: {} } },
    get localStorage() { throw new Error("存储不可用"); },
  };
  runInNewContext(`(${restoreTheme.toString()})();`, browser);
  assert.equal(browser.document.documentElement.dataset.theme, "light");
  runInNewContext(`(${applyTheme.toString()})("dark");`, browser);
  assert.equal(browser.document.documentElement.dataset.theme, "dark");
});
