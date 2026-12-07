import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import * as booking from "../lib/booking.ts";
import * as format from "../lib/format.ts";

const componentUrl = new URL("../features/chat/travel-booking.tsx", import.meta.url);
const compiled = ts.transpileModule(readFileSync(componentUrl, "utf8"), {
  compilerOptions: { target: ts.ScriptTarget.ES2017, jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS },
}).outputText;
const components = {};
const requireComponent = createRequire(componentUrl);
runInNewContext(compiled, {
  exports: components,
  require: name => ({
    "../../lib/booking": booking,
    "../../lib/format": format,
  }[name] ?? requireComponent(name)),
});

test("查询候选使用组件库卡片，并保留来源、金额与预订入口", () => {
  const result = {
    search_id: "search", product_type: "train", queried_at: "2026-12-06T08:00:00Z",
    expires_at: "2040-12-07T00:00:00Z", candidates: [{ candidate_id: "train", product_type: "train",
      title: "G6054 深圳北→广州南", source_url: "https://example.com/train", price: "74.50",
      price_basis: "per_person", bookable: true, blocking_reasons: [],
      details: { train_no: "G6054", departure_station: "深圳北", arrival_station: "广州南", seat_type: "二等座" } }],
  };
  const html = renderToStaticMarkup(createElement(components.TravelResults, { result, now: 0 }));
  assert.match(html, /ant-card/);
  assert.match(html, /深圳北/);
  assert.match(html, /74\.50/);
  assert.match(html, /选择预订/);
  assert.match(html, /https:\/\/example.com\/train/);
});

test("查询结果显示北京时间和精确查询时间", () => {
  const result = {
    search_id: "search", product_type: "hotel", queried_at: "2026-12-06T23:23:45Z",
    expires_at: "2026-12-07T00:00:00Z", candidates: [],
  };
  const html = renderToStaticMarkup(createElement(components.TravelResults, { result, now: 0 }));
  assert.match(html, /datetime="2026-12-06T23:23:45Z">2026\/12\/07 07:23:45<\/time>/i);
  assert.match(html, /北京时间/);
});

test("酒店草稿提供重新选房型入口", () => {
  const draft = {
    draft_id: "draft", revision: 1, title: "商务大床房", product_type: "hotel",
    details: { hotel_name: "测试酒店" }, expires_at: "2026-12-07T00:00:00Z",
    missing_fields: [], total_amount: "459.00",
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0 }));
  assert.match(html, /<button[^>]*>重新选择房型<\/button>/);
});

test("Rolling 酒店卡片显示正确来源和模拟计价依据", () => {
  const result = {
    search_id: "rolling-search", source: "rolling", product_type: "hotel",
    queried_at: "2026-12-06T08:00:00Z", expires_at: "2026-12-07T00:00:00Z",
    candidates: [{ candidate_id: "room", source: "rolling", product_type: "hotel", title: "标准大床房",
      source_url: "https://rollinggo.cn/hotel", price: "263.00", raw_price: "263",
      price_basis: "per_room_night", bookable: true, blocking_reasons: [],
      quote_notice: "按 Rolling 房型均价计算本地模拟金额，非供应商最终成交价。",
      details: { hotel_name: "测试酒店", room_type: "标准大床房" } }],
  };
  const html = renderToStaticMarkup(createElement(components.TravelResults, { result, now: 0 }));
  assert.match(html, /Rolling酒店住宿查询结果/);
  assert.match(html, /Rolling来源/);
  assert.match(html, /本地模拟金额/);
  assert.doesNotMatch(html, /美团/);
  assert.match(html, /选择预订/);
});

test("Rolling 草稿在提交前显示计价说明和每间入住人数", () => {
  const draft = {
    draft_id: "draft", revision: 1, source: "rolling", title: "标准大床房", product_type: "hotel",
    details: { hotel_name: "测试酒店" }, expires_at: "2026-12-07T00:00:00Z",
    missing_fields: [], total_amount: "1052.00", quote_notice: "Rolling 房型均价，本地模拟金额。",
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0 }));
  assert.match(html, /本地模拟金额/);
  assert.match(html, /每间成人数/);
});

test("高铁乘车人使用必填姓名和联系方式输入框，并提供添加入口", () => {
  const draft = {
    draft_id: "train-draft", revision: 1, title: "G6013 长沙南→深圳北", product_type: "train",
    details: { passengers: ["张三", "李四"], passenger_phones: ["13800138000", "13900139000"] },
    expires_at: "2040-12-07T00:00:00Z", missing_fields: [], total_amount: "753.00", ready: true,
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0 }));
  assert.doesNotMatch(html, /<textarea/);
  assert.equal((html.match(/name="passengers"/g) ?? []).length, 2);
  assert.equal((html.match(/type="tel"/g) ?? []).length, 2);
  assert.equal((html.match(/required=""/g) ?? []).length, 4);
  assert.match(html, /value="13800138000"/);
  assert.match(html, /添加乘车人/);
  assert.match(html, /移除第 2 位乘车人/);
});

test("旧高铁草稿缺少联系方式时不能直接提交审批", () => {
  const draft = {
    draft_id: "train-draft", revision: 1, title: "G6013", product_type: "train",
    details: { passengers: ["张三"] }, expires_at: "2040-12-07T00:00:00Z",
    missing_fields: [], total_amount: "376.50", ready: true,
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0, approvalsEnabled: true }));
  assert.match(html, /<button[^>]*disabled=""[^>]*>确认总额并提交审批<\/button>/);
});

test("酒店入住人逐条填写姓名，保留已有名单并提供增删入口", () => {
  const draft = {
    draft_id: "hotel-draft", revision: 1, title: "标准大床房", product_type: "hotel", source: "rolling",
    details: { guest_names: ["张三", "李四"], room_count: 2, adult_count: 2, child_count: 0 },
    expires_at: "2040-12-07T00:00:00Z", missing_fields: [], total_amount: "526.00", ready: true,
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0 }));
  assert.doesNotMatch(html, /<textarea/);
  assert.equal((html.match(/name="guest_names"/g) ?? []).length, 2);
  assert.match(html, /aria-label="第 2 位入住人姓名"/);
  assert.match(html, /value="李四"/);
  assert.match(html, /添加入住人/);
  assert.match(html, /移除第 2 位入住人/);
  assert.doesNotMatch(html, /type="tel"/);
  assert.match(html, /role="spinbutton"/);
  assert.match(html, /name="room_count"/);
  assert.match(html, /name="adult_count"/);
  assert.match(html, /aria-valuemin="1"/);
});

test("机票草稿提供独立乘机人输入框，缺少姓名时不能提交", () => {
  const draft = {
    draft_id: "flight-draft", revision: 1, title: "CZ1234", product_type: "flight",
    details: {}, expires_at: "2040-12-07T00:00:00Z", missing_fields: [], total_amount: "800.00", ready: true,
  };
  const html = renderToStaticMarkup(createElement(components.BookingDraftForm, { draft, now: 0, approvalsEnabled: true }));
  assert.doesNotMatch(html, /<textarea/);
  assert.match(html, /aria-label="第 1 位乘机人姓名"/);
  assert.match(html, /添加乘机人/);
  assert.match(html, /<button[^>]*disabled=""[^>]*>确认总额并提交审批<\/button>/);
});
