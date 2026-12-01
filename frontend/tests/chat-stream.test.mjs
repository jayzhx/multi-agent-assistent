import test from "node:test";
import assert from "node:assert/strict";
import * as client from "../lib/api.ts";

function streamResponse(text, size = 1) {
  const bytes = new TextEncoder().encode(text);
  return new Response(new ReadableStream({
    start(controller) {
      for (let index = 0; index < bytes.length; index += size)
        controller.enqueue(bytes.slice(index, index + size));
      controller.close();
    },
  }), { headers: { "Content-Type": "text/event-stream" } });
}

test("中文跨字节分片仍按顺序输出流程和正文，不等待连接关闭", async () => {
  assert.equal(typeof client.streamChat, "function");
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async (url, options) => {
      assert.equal(url, "/api/chat/stream");
      assert.equal(options.credentials, "include");
      return streamResponse(': keep-alive\r\n\r\ndata: {"type":"step","id":"1","title":"查询航班","status":"running"}\r\n\r\ndata: {"type":"delta","content":"你好"}\n\ndata: {"type":"done","response":"你好"}\n\n');
    };
    const events = [];
    await client.streamChat("查询航班", (event) => events.push(event));
    assert.deepEqual(events.map((event) => event.type), ["step", "delta", "done"]);
    assert.equal(events[1].content, "你好");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("流提前结束或返回错误时保留失败状态，不能当作回答完成", async () => {
  assert.equal(typeof client.streamChat, "function");
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => streamResponse('data: {"type":"delta","content":"部分回复"}\n\n');
    await assert.rejects(client.streamChat("查询", () => {}), /中断/);
    globalThis.fetch = async () => streamResponse('data: {"type":"error","message":"处理失败"}\n\n');
    await assert.rejects(client.streamChat("查询", () => {}), /处理失败/);
    globalThis.fetch = async () => Response.json({ detail: "请先登录" }, { status: 401 });
    await assert.rejects(client.streamChat("查询", () => {}), (error) => error.status === 401);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("后续会话请求等待整段流结束，避免途中切换会话 Cookie", async () => {
  assert.equal(typeof client.streamChat, "function");
  const originalFetch = globalThis.fetch;
  let controller;
  const requests = [];
  try {
    globalThis.fetch = async (url) => {
      requests.push(url);
      if (url === "/api/chat/stream") return new Response(new ReadableStream({ start(value) { controller = value; } }), { headers: { "Content-Type": "text/event-stream" } });
      return Response.json({ session_id: "new" });
    };
    const sending = client.streamChat("查询", () => {});
    await new Promise((resolve) => setImmediate(resolve));
    const switching = client.api("/sessions/new/activate", { method: "POST" });
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(requests, ["/api/chat/stream"]);
    controller.enqueue(new TextEncoder().encode('data: {"type":"done","response":"完成"}\n\n'));
    controller.close();
    await Promise.all([sending, switching]);
    assert.equal(requests[1], "/api/sessions/new/activate");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
