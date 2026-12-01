"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  CarFront,
  Hotel,
  MapPinned,
  Plane,
  RefreshCw,
  Search,
  Ticket,
} from "lucide-react";
import { api, errorMessage } from "../../lib/api";
import { dateTime, money, orderTypeLabels } from "../../lib/format";
import type { OrderListPayload } from "../../lib/types";
import {
  EmptyState,
  Notice,
  PageHeader,
  Pagination,
  Spinner,
  StatusBadge,
} from "../../components/ui";

export const serviceIcons = {
  flight: Plane,
  hotel: Hotel,
  car: CarFront,
  trip: MapPinned,
};
export function OrderList() {
  const params = useSearchParams();
  const queryRef = useRef(params.toString());
  useEffect(() => { queryRef.current = params.toString(); }, [params]);
  const router = useRouter();
  const type = params.get("type") ?? "";
  const status = params.get("status") ?? "";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [data, setData] = useState<OrderListPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const query = new URLSearchParams({
      page: String(page),
      page_size: "10",
      ...(type ? { order_type: type } : {}),
      ...(status ? { status } : {}),
    });
    api<OrderListPayload>(`/orders?${query}`, { signal: controller.signal })
      .then(setData)
      .catch((error) => {
        if (!controller.signal.aborted) setError(errorMessage(error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [page, type, status, revision]);
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible")
        setRevision((value) => value + 1);
    }, 20000);
    return () => window.clearInterval(timer);
  }, []);
  function change(key: string, value: string) {
    const next = new URLSearchParams(queryRef.current);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "page") next.delete("page");
    queryRef.current = next.toString();
    router.push(`/orders${next.size ? `?${next}` : ""}`, { scroll: false });
  }
  return (
    <div className="content-page">
      <PageHeader
        eyebrow="每一份安排，清晰可见"
        title="我的订单"
        description="管理你的航班、酒店、租车与本地游安排。"
        actions={
          <button
            className="button secondary"
            disabled={loading}
            onClick={() => setRevision((value) => value + 1)}
          >
            <RefreshCw size={17} aria-hidden="true" />
            刷新订单
          </button>
        }
      />
      <section className="panel order-list-panel">
        <div className="toolbar order-toolbar">
          <div className="filter-fields">
            <label className="field compact-field">
              服务类型
              <select
                value={type}
                onChange={(event) => change("type", event.target.value)}
              >
                <option value="">全部类型</option>
                {Object.entries(orderTypeLabels).map(([value, label]) => (
                  <option value={value} key={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field compact-field">
              订单状态
              <select
                value={status}
                onChange={(event) => change("status", event.target.value)}
              >
                <option value="">全部状态</option>
                <option value="pending">待处理</option>
                <option value="processing">处理中</option>
                <option value="confirmed">已确认</option>
                <option value="cancelled">已取消</option>
                <option value="failed">处理失败</option>
              </select>
            </label>
          </div>
          <span className="muted list-hint">
            <Search size={15} aria-hidden="true" />
            仅显示当前账号的订单
          </span>
        </div>
        {error ? (
          <div className="inset">
            <Notice>{error}</Notice>
            <button
              className="button secondary"
              onClick={() => setRevision((value) => value + 1)}
            >
              重新读取订单
            </button>
          </div>
        ) : loading ? (
          <div className="loading-panel">
            <Spinner label="正在读取订单" />
          </div>
        ) : data?.orders.length ? (
          <>
            <div className="order-list-head">
              <span>订单与服务</span>
              <span>服务时间</span>
              <span>订单金额</span>
              <span>状态</span>
              <span />
            </div>
            <div className="order-items">
              {data.orders.map((order) => {
                const Icon = serviceIcons[order.order_type] ?? Ticket;
                return (
                  <Link
                    className="order-item"
                    href={`/orders/${order.id}`}
                    key={order.id}
                  >
                    <div className="order-identity">
                      <span
                        className={`service-icon ${order.order_type === "hotel" ? "purple" : order.order_type === "car" ? "green" : order.order_type === "trip" ? "orange" : "blue"}`}
                      >
                        <Icon size={23} aria-hidden="true" />
                      </span>
                      <div>
                        <strong>
                          {orderTypeLabels[order.order_type] ?? "出行订单"}
                        </strong>
                        <span>{order.order_no}</span>
                        <small>创建于 {dateTime(order.created_at)}</small>
                      </div>
                    </div>
                    <div className="order-dates">
                      <span>{dateTime(order.service_start_at)}</span>
                      {order.service_end_at && (
                        <small>至 {dateTime(order.service_end_at)}</small>
                      )}
                    </div>
                    <strong className="order-amount">
                      {money(order.total_amount_minor, order.currency)}
                    </strong>
                    <StatusBadge status={order.status} />
                    <ArrowRight size={17} aria-hidden="true" />
                  </Link>
                );
              })}
            </div>
          </>
        ) : (
          <EmptyState
            title={type || status ? "没有符合条件的订单" : "还没有出行订单"}
            description={
              type || status
                ? "试着调整服务类型或订单状态，再查看一次。"
                : "在出行助手中查询并确认预订后，订单会显示在这里。"
            }
            action={
              type || status ? (
                <button
                  className="button secondary"
                  onClick={() => router.push("/orders")}
                >
                  清除筛选
                </button>
              ) : (
                <Link className="button primary" href="/">
                  去规划一次出行
                  <ArrowRight size={17} aria-hidden="true" />
                </Link>
              )
            }
            icon={<Ticket size={30} aria-hidden="true" />}
          />
        )}
        {!error && !loading && data && (
          <Pagination
            page={data.pagination.page}
            pageSize={data.pagination.page_size}
            total={data.pagination.total}
            onChange={(value) => change("page", String(value))}
          />
        )}
      </section>
      <p className="page-footnote">
        预订与变更以实际供应商处理结果为准，敏感操作需要先确认。
      </p>
    </div>
  );
}
