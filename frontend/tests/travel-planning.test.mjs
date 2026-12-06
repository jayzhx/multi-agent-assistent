import test from "node:test";
import assert from "node:assert/strict";
import { initialTravelDraft, validateTravelDraft } from "../features/travel-planning/travel-data.ts";

const cities = ["广州", "深圳"];
const valid = { origin: "广州", destination: "深圳", days: "3", traveler_count: "2", budget: "1500" };

test("旅行表单只默认天数和人数，不预填城市与预算", () => {
  assert.deepEqual(initialTravelDraft(), { origin: "", destination: "", days: "3", traveler_count: "2", budget: "" });
  assert.notEqual(initialTravelDraft(), initialTravelDraft());
});

test("校验后得到与后端一致的五项请求参数", () => {
  assert.deepEqual(validateTravelDraft(valid, cities), { payload: {
    origin: "广州", destination: "深圳", days: 3, traveler_count: 2, budget: 1500,
  }, errors: {} });
});

test("出发地允许知识库外城市，目的地仍限定为知识库城市", () => {
  assert.equal(validateTravelDraft({ ...valid, origin: "长沙" }, cities).payload?.origin, "长沙");
  assert.ok(validateTravelDraft({ ...valid, origin: "  " }, cities).errors.origin);
  assert.ok(validateTravelDraft({ ...valid, origin: "城".repeat(101) }, cities).errors.origin);
  assert.ok(validateTravelDraft({ ...valid, destination: "上海" }, cities).errors.destination);
  assert.equal(validateTravelDraft(valid, []).payload, null);
});

test("天数、人数边界与总预算均在提交前校验", () => {
  for (const [key, values] of Object.entries({ days: ["0", "15", "1.5", ""], traveler_count: ["0", "100", "1.5", ""], budget: ["0", "-1", "Infinity", "", "abc"] })) {
    for (const value of values) {
      const result = validateTravelDraft({ ...valid, [key]: value }, cities);
      assert.ok(result.errors[key], `${key}=${value}`);
      assert.equal(result.payload, null);
    }
  }
  assert.ok(validateTravelDraft({ ...valid, days: "14", traveler_count: "99", budget: "0.01" }, cities).payload);
});
