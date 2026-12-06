import test from "node:test";
import assert from "node:assert/strict";
import * as travel from "../features/travel-planning/travel-data.ts";

const plan = {
  request: { origin: "长沙", destination: "深圳", days: 1, traveler_count: 2, budget: 1500 },
  title: "深圳一日游", summary: "完整方案", transport: "乘坐高铁", transport_options: [],
  days: [{ day: 1, title: "城市漫步", stops: [{
    place: { id: "P1", name: "莲花山公园", address: "深圳市福田区红荔路", city: "深圳市", location: [114.05, 22.55] },
    visit_minutes: 90, note: "登高欣赏城市景观。",
  }], legs: [], dining: "本地餐饮", lodging: "市中心" }],
  budget: { intercity: 400, local_transport: 100, lodging: 300, dining: 200, tickets: 100, reserve: 100, total: 1200, per_person: 600, over_budget: 0 },
  tips: ["提前预约"], sources: ["城市攻略"],
};

function createSaver(send, onChange = () => {}) {
  assert.equal(typeof travel.createTravelPlanSaver, "function", "应提供隔离每份生成结果的主动保存流程");
  let key = 0;
  return travel.createTravelPlanSaver(send, onChange, () => `plan-key-${++key}`);
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

test("生成和暂不保存都不发送保存请求，之后仍可主动保存完整快照", async () => {
  const sent = [];
  const saver = createSaver(async payload => { sent.push(payload); return { id: 9, created_time: "2026-12-06T10:00:00Z", plan: payload.plan }; });
  const snapshot = structuredClone(plan);
  saver.setPlan(snapshot);
  assert.equal(saver.getState().status, "pending");
  saver.decline();
  assert.equal(saver.getState().status, "declined");
  assert.equal(sent.length, 0);
  snapshot.title = "外部修改";
  await saver.save();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].save_key, "plan-key-1");
  assert.deepEqual(sent[0].plan, plan);
  assert.equal(saver.getState().status, "saved");
  assert.equal(saver.getState().savedId, 9);
  await saver.save();
  assert.equal(sent.length, 1);
});

test("保存中阻止重复提交，失败重试复用同一幂等 key", async () => {
  const first = deferred();
  const sent = [];
  const saver = createSaver(async payload => { sent.push(payload); if (sent.length === 1) return first.promise; return { id: 12, created_time: "2026-12-06", plan }; });
  saver.setPlan(plan);
  const saving = saver.save();
  await saver.save();
  saver.decline();
  assert.equal(saver.getState().status, "saving");
  assert.equal(sent.length, 1);
  first.reject(new Error("网络中断"));
  await saving;
  assert.equal(saver.getState().status, "error");
  assert.equal(saver.getState().error, "网络中断");
  await saver.save();
  assert.equal(sent.length, 2);
  assert.equal(sent[1].save_key, "plan-key-1");
  assert.equal(saver.getState().status, "saved");
});

test("新方案生成后清空旧保存状态并忽略旧异步成功", async () => {
  const old = deferred();
  const sent = [];
  const saver = createSaver(async payload => { sent.push(payload); return sent.length === 1 ? old.promise : { id: 22, created_time: "2026-12-06", plan: payload.plan }; });
  saver.setPlan(plan);
  const saving = saver.save();
  saver.setPlan({ ...plan, title: "重新生成的方案" });
  old.resolve({ id: 11, created_time: "2026-12-06", plan });
  await saving;
  assert.equal(saver.getState().status, "pending");
  assert.equal(saver.getState().savedId, null);
  await saver.save();
  assert.equal(sent[1].save_key, "plan-key-2");
  assert.equal(sent[1].plan.title, "重新生成的方案");
  assert.equal(saver.getState().savedId, 22);
});

test("账号或会话重置后，旧响应不能恢复方案或保存状态", async () => {
  const old = deferred();
  let count = 0;
  const saver = createSaver(async () => { count++; return old.promise; });
  saver.setPlan(plan);
  const saving = saver.save();
  saver.reset();
  old.reject(new Error("旧账号请求失败"));
  await saving;
  assert.deepEqual(saver.getState(), { status: "idle", error: "", savedId: null });
  await saver.save();
  assert.equal(count, 1);
});

test("修改条件并开始重新生成时，中断旧保存且重试仍使用原 key", async () => {
  const old = deferred();
  const sent = [];
  const saver = createSaver(async (payload, signal) => { sent.push({ payload, signal }); return sent.length === 1 ? old.promise : { id: 5, created_time: "2026-12-06", plan }; });
  saver.setPlan(plan);
  const saving = saver.save();
  saver.cancel();
  assert.equal(sent[0].signal.aborted, true);
  old.resolve({ id: 4, created_time: "2026-12-06", plan });
  await saving;
  assert.equal(saver.getState().status, "pending");
  await saver.save();
  assert.equal(sent[1].payload.save_key, "plan-key-1");
  assert.equal(saver.getState().savedId, 5);
});

test("非安全上下文没有 randomUUID 时仍生成符合版本四格式的幂等 key", () => {
  assert.equal(typeof travel.createTravelSaveKey, "function", "应支持 getRandomValues 生成保存 UUID");
  const key = travel.createTravelSaveKey({ getRandomValues: bytes => bytes.fill(0) });
  assert.equal(key, "00000000-0000-4000-8000-000000000000");
  assert.equal(travel.createTravelSaveKey({ randomUUID: () => "ready-uuid" }), "ready-uuid");
});
