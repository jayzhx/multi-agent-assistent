import test from "node:test";
import assert from "node:assert/strict";
import { api } from "../lib/api.ts";

test("删除会话等待旧会话读取结束，防止旧 Cookie 恢复已删除会话", async () => {
  const originalFetch = globalThis.fetch;
  const requests = [];
  let releaseRead;
  const read = new Promise(resolve => { releaseRead = resolve; });
  try {
    globalThis.fetch = async (url, options) => {
      requests.push([url, options.method ?? "GET"]);
      if (url === "/api/session") return read;
      return Response.json({ success: true });
    };
    const current = api("/session");
    await new Promise(resolve => setImmediate(resolve));
    const deletion = api("/sessions/old-session", { method: "DELETE" });
    await new Promise(resolve => setImmediate(resolve));
    const beforeRelease = [...requests];
    releaseRead(Response.json({ session_id: "old-session" }));
    await Promise.all([current, deletion]);
    assert.deepEqual(beforeRelease, [["/api/session", "GET"]]);
    assert.deepEqual(requests, [["/api/session", "GET"], ["/api/sessions/old-session", "DELETE"]]);
  } finally {
    releaseRead(Response.json({ session_id: "old-session" }));
    globalThis.fetch = originalFetch;
  }
});
