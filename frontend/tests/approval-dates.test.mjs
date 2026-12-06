import test from "node:test";
import assert from "node:assert/strict";
import { bookingTotal } from "../lib/approval-dates.ts";

test("approval date changes recalculate nights, days and amount", () => {
  assert.deepEqual(bookingTotal("2026-12-12", "2026-12-14", 133), {
    duration: 2,
    amount: 266,
  });
  assert.deepEqual(bookingTotal("2026-12-12", "2026-12-15", 299), {
    duration: 3,
    amount: 897,
  });
});

test("invalid or incomplete dates cannot produce a booking total", () => {
  assert.equal(bookingTotal("2026-12-12", "2026-12-12", 133), null);
  assert.equal(bookingTotal("", "2026-12-14", 133), null);
  assert.equal(bookingTotal("2026-02-30", "2026-03-02", 133), null);
});
