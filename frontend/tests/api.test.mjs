import test from "node:test";
import assert from "node:assert/strict";
import { api, ApiError } from "../lib/api.ts";

test("请求保持同源 Cookie 并发送 JSON", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, "/api/chat");
      assert.equal(options.credentials, "include");
      assert.equal(options.body, '{"message":"查询航班"}');
      return Response.json({ response: "查询结果" });
    };
    assert.deepEqual(
      await api("/chat", {
        method: "POST",
        body: JSON.stringify({ message: "查询航班" }),
      }),
      { response: "查询结果" },
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("HTTP 200 中的 error 字段不能被当作成功", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => Response.json({ error: "业务请求失败" });
    await assert.rejects(
      api("/chat"),
      (error) => error instanceof ApiError && error.message === "业务请求失败",
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("422 字段错误可以安全转换为可读文字", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      Response.json(
        { detail: [{ loc: ["body", "start_date"], msg: "日期无效" }] },
        { status: 422 },
      );
    await assert.rejects(
      api("/orders/1/update-request"),
      (error) => error.status === 422 && error.message.includes("日期无效"),
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("产品导入错误保留工作表、行号和字段详情", async () => {
  const originalFetch = globalThis.fetch;
  const detail = { message: "产品导入校验未通过，整批未写入。", error_count: 1,
    errors: [{ sheet: "hotel_products", row: 8, field: "price", message: "价格不能为负数" }] };
  try {
    globalThis.fetch = async () => Response.json({ detail }, { status: 422 });
    await assert.rejects(api("/admin/products/import?filename=products.xlsx&dry_run=true", { method: "POST" }), error => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 422);
      assert.equal(error.message, detail.message);
      assert.deepEqual(error.details, detail);
      return true;
    });
  } finally { globalThis.fetch = originalFetch; }
});

test("产品文件按二进制上传并保留同源身份", async () => {
  const originalFetch = globalThis.fetch;
  const file = new File(["xlsx contents"], "广州产品.xlsx");
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, "/api/admin/products/import?filename=products.xlsx&dry_run=true");
      assert.equal(options.body, file);
      assert.equal(options.credentials, "include");
      assert.equal(options.headers["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
      return Response.json({ valid: true, dry_run: true });
    };
    await api("/admin/products/import?filename=products.xlsx&dry_run=true", { method: "POST", body: file,
      headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" } });
  } finally { globalThis.fetch = originalFetch; }
});

test("非 JSON 的网关故障不会泄露 HTML 错误页", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response("<html>proxy failure</html>", { status: 502 });
    await assert.rejects(
      api("/session"),
      (error) => error.status === 502 && error.message === "服务暂时不可用，请稍后重试。",
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("登录失效时统一提示并保留 401 状态", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      Response.json({ detail: "请先登录" }, { status: 401 });
    await assert.rejects(
      api("/orders"),
      (error) => error instanceof ApiError && error.status === 401 && error.message === "登录已过期，请重新登录",
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("非 JSON 的 401 也提示登录过期并通知业务页面退出", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  let expiredEvents = 0;
  try {
    globalThis.window = new EventTarget();
    globalThis.window.addEventListener("travel:unauthorized", () => expiredEvents++);
    globalThis.fetch = async () => new Response("<html>Unauthorized</html>", { status: 401 });
    for (const path of ["/orders", "/auth/me"]) {
      await assert.rejects(api(path), error => error instanceof ApiError && error.status === 401 && error.message === "登录已过期，请重新登录");
    }
    assert.equal(expiredEvents, 1);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalWindow === undefined) delete globalThis.window;
    else globalThis.window = originalWindow;
  }
});

test("登录时的账号密码错误保留原提示", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => Response.json({ error: "用户名或密码错误。" }, { status: 401 });
    await assert.rejects(api("/auth/login", { method: "POST" }), error => error.status === 401 && error.message === "用户名或密码错误。");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("会话切换等待会写 Cookie 的旧会话请求完成", async () => {
  const originalFetch = globalThis.fetch;
  const requests = [];
  let finishSession;
  try {
    globalThis.fetch = async (url) => {
      requests.push(url);
      if (url === "/api/session")
        await new Promise((resolve) => {
          finishSession = resolve;
        });
      return Response.json({ session_id: "example" });
    };
    const reading = api("/session");
    await new Promise((resolve) => setImmediate(resolve));
    const switching = api("/sessions/next/activate", { method: "POST" });
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(requests, ["/api/session"]);
    finishSession();
    await Promise.all([reading, switching]);
    assert.deepEqual(requests, ["/api/session", "/api/sessions/next/activate"]);
  } finally {
    finishSession?.();
    globalThis.fetch = originalFetch;
  }
});

test("不把空 JSON 当作有效接口对象", async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => Response.json(null);
    await assert.rejects(api("/orders"), (error) => error instanceof ApiError);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("慢执行记录读取不会阻塞退出请求", async () => {
  const originalFetch = globalThis.fetch;
  let finishLog;
  let logoutStarted = false;
  try {
    globalThis.fetch = async (url) => {
      if (url === '/api/operation-log') await new Promise((resolve) => { finishLog = resolve; });
      if (url === '/api/auth/logout') logoutStarted = true;
      return Response.json({ success: true });
    };
    const logs = api('/operation-log');
    await new Promise((resolve) => setImmediate(resolve));
    const logout = api('/auth/logout', { method: 'POST' });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(logoutStarted, true);
    finishLog();
    await Promise.all([logs, logout]);
  } finally { finishLog?.(); globalThis.fetch = originalFetch; }
});

test("修改待审批日期的写请求按会话顺序执行", async () => {
  const originalFetch = globalThis.fetch;
  const requests = [];
  let finishPending;
  try {
    globalThis.fetch = async (url) => {
      requests.push(url);
      if (url === "/api/pending-action/booking-dates")
        await new Promise((resolve) => { finishPending = resolve; });
      return Response.json({ success: true });
    };
    const update = api("/pending-action/booking-dates", { method: "POST", body: "{}" });
    await new Promise((resolve) => setImmediate(resolve));
    const switchSession = api("/sessions/next/activate", { method: "POST" });
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(requests, ["/api/pending-action/booking-dates"]);
    finishPending();
    await Promise.all([update, switchSession]);
    assert.deepEqual(requests, ["/api/pending-action/booking-dates", "/api/sessions/next/activate"]);
  } finally { finishPending?.(); globalThis.fetch = originalFetch; }
});
