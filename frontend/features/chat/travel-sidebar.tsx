"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, CarFront, Hotel, Plane, RefreshCw, ShieldCheck } from "lucide-react";
import { Notice, Spinner, StatusBadge } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { dateTime, money, orderTypeLabels } from "../../lib/format";
import type { Order, OrderListPayload } from "../../lib/types";
import { ExecutionLog } from "./execution-log";
import { useWorkspace } from "./workspace-provider";

const orderIcons = { flight: Plane, hotel: Hotel, car: CarFront };

function RecentOrders({ onNavigate }: { onNavigate?: () => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<OrderListPayload>("/orders?page=1&page_size=3", { signal: controller.signal })
      .then(data => {
        if (!Array.isArray(data.orders)) throw new Error("未能读取最近订单，请重试。");
        if (!controller.signal.aborted) setOrders(data.orders.slice(0, 3));
      })
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [revision]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") setRevision(value => value + 1);
    }, 20000);
    return () => window.clearInterval(timer);
  }, []);
  return <section className="travel-panel-section" aria-labelledby="recent-orders-title">
    <header className="travel-section-heading"><div><h3 id="recent-orders-title">最近订单</h3><p>当前账户最近的出行安排</p></div>
      <button className="button icon-button secondary travel-refresh" type="button" aria-label="刷新最近订单"
        title="刷新最近订单" disabled={loading} onClick={() => setRevision(value => value + 1)}>
        <RefreshCw size={15} aria-hidden="true" />
      </button>
    </header>
    {error && <><Notice>{error}</Notice>{orders?.length ? <p className="travel-panel-hint">以下保留上次成功读取的订单。</p> : null}</>}
    {loading && orders === null && <Spinner label="正在读取最近订单" />}
    {orders?.map(order => {
      const Icon = orderIcons[order.order_type] ?? Plane;
      return <Link key={order.id} href={`/orders/${order.id}`} className="travel-order" onClick={onNavigate}>
        <div className="travel-order-heading"><span className="travel-order-icon"><Icon size={18} aria-hidden="true" /></span>
          <div><strong>{orderTypeLabels[order.order_type] ?? "出行订单"}</strong><small>{order.order_no}</small></div>
          <ArrowUpRight size={15} aria-hidden="true" />
        </div>
        <div className="travel-order-state"><StatusBadge status={order.status} /><strong>{money(order.total_amount)}</strong></div>
        <p>{order.service_start_at ? "出行" : "创建"} · {dateTime(order.service_start_at || order.created_time, true)}</p>
      </Link>;
    })}
    {orders?.length === 0 && !error && <p className="travel-panel-empty">还没有订单，预订后可在此查看。</p>}
    <Link className="text-button travel-all-orders" href="/orders" onClick={onNavigate}>查看全部订单<ArrowUpRight size={14} aria-hidden="true" /></Link>
  </section>;
}

export function TravelSidebar({ showHeading = true, onNavigate }: { showHeading?: boolean; onNavigate?: () => void }) {
  const { pending, pendingReady } = useWorkspace();
  const detail = pending?.approval_details?.[0];
  const detailCount = pending?.approval_details?.length ?? 0;
  const fields = detail?.fields.filter(field => !/产品\s*ID|订单\s*ID|thread_id|session_id|tool_/i.test(field.label)).slice(0, 4) ?? [];
  return <aside className="travel-sidebar" aria-label="出行辅助">
    {showHeading && <header className="travel-sidebar-heading"><h2>出行辅助</h2><p>确认操作与近期订单</p></header>}
    <section className="travel-panel-section" aria-labelledby="travel-pending-title">
      <header className="travel-section-heading"><h3 id="travel-pending-title"><ShieldCheck size={17} aria-hidden="true" />待确认操作</h3>
        {pending && <span className="badge warning">待你确认</span>}
      </header>
      {!pendingReady ? <Spinner label="正在读取确认状态" /> : pending ? <div className="travel-pending-summary">
        <strong>{detail?.title || "出行操作确认"}</strong>
        {fields.length ? <dl>{fields.map((field, index) => <div key={`${field.label}-${index}`}><dt>{field.label}</dt><dd>{field.value}</dd></div>)}</dl>
          : <p>{pending.approval_summary || "请先核对助手提供的业务内容。"}</p>}
        {detailCount > 1 && <p className="travel-panel-hint">包含 {detailCount} 项操作，请查看完整内容。</p>}
        <Link className="button primary small" href="/actions" onClick={onNavigate}>查看并确认<ArrowUpRight size={14} aria-hidden="true" /></Link>
      </div> : <p className="travel-panel-empty">当前会话暂无待确认操作。</p>}
    </section>
    <RecentOrders onNavigate={onNavigate} />
    <section className="travel-panel-section travel-execution-section"><ExecutionLog /></section>
  </aside>;
}
