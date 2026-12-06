import test from "node:test";
import assert from "node:assert/strict";
import * as booking from "../lib/booking.ts";

test("姓名按换行和中文分隔符拆分，空项忽略且姓名内空格保留", () => {
  assert.deepEqual(booking.parseNames(" 张三、李四\n Ana María ， \n"), ["张三", "李四", "Ana María"]);
});

test("乘车人联系电话支持手机、座机和国际区号，拒绝不完整号码", () => {
  for (const phone of ["13800138000", "010-12345678", "+86 13800138000", "+1 (415) 555-0123"])
    assert.equal(booking.validPassengerPhone(phone), true, phone);
  for (const phone of ["", "   ", "123", "abcdefg", "1234567890123456", "+(1234567)"])
    assert.equal(booking.validPassengerPhone(phone), false, phone);
});

test("旧消息里的低版本草稿不会替换已收到的新版本", () => {
  const latest = { draft_id: "draft-1", revision: 3, submitted: true };
  assert.deepEqual(booking.latestDraftLocations([
    { booking_drafts: [{ draft_id: "draft-1", revision: 1 }, { draft_id: "draft-2", revision: 2 }] },
    { booking_drafts: [{ draft_id: "draft-1", revision: 3 }] },
    { booking_drafts: [{ draft_id: "draft-1", revision: 2 }] },
    { booking_drafts: [latest] },
  ]), new Map([["draft-1", { draft: latest, messageIndex: 3 }], ["draft-2", {
    draft: { draft_id: "draft-2", revision: 2 }, messageIndex: 0,
  }]]));
});

test("来源链接仅允许绝对 HTTP 和 HTTPS 地址", () => {
  assert.equal(booking.sourceHref("https://example.com/offer"), "https://example.com/offer");
  assert.equal(booking.sourceHref("http://example.com/offer"), "http://example.com/offer");
  for (const url of ["javascript:alert(1)", "data:text/html,bad", "//example.com/offer", "/orders"]) {
    assert.equal(booking.sourceHref(url), undefined);
  }
});

test("订单变更正确打包火车目标、姓名和版本，忽略未填写的可选字段", () => {
  assert.deepEqual(booking.orderUpdateBody("train", { new_train_id: 9, passengers: "张三、李四" }), {
    new_train_id: 9, passengers: ["张三", "李四"],
  });
  assert.deepEqual(booking.orderUpdateBody("hotel", {
    start_date: "2026-12-10", end_date: "2026-12-11", room_count: 2, child_count: 0, guest_names: "张三",
  }), { start_date: "2026-12-10", end_date: "2026-12-11", room_count: 2, child_count: 0, guest_names: ["张三"] });
  assert.deepEqual(booking.orderUpdateBody("flight", { draft_id: " draft-1 ", draft_revision: 2 }), {
    draft_id: "draft-1", draft_revision: 2,
  });
});
