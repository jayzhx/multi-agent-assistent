import test from "node:test";
import assert from "node:assert/strict";
import nextConfig from "../next.config.ts";

test("接口代理等待时间覆盖旅行方案的生成超时，不再沿用默认三十秒", () => {
  assert.ok(nextConfig.experimental.proxyTimeout >= 225000);
});
