"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  CalendarDays,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api, errorMessage } from "../../lib/api";
import {
  dateTime,
  money,
  orderTypeLabels,
  orderDetailRows,
} from "../../lib/format";
import type { OrderDetail as OrderDetailData } from "../../lib/types";
import {
  Dialog,
  Notice,
  PageHeader,
  Spinner,
  StatusBadge,
} from "../../components/ui";
import { useWorkspace } from "../chat/workspace-provider";

export function OrderDetail({ id }: { id: string }) {
  const workspace = useWorkspace();
  const [order, setOrder] = useState<OrderDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<"cancel" | "update" | null>(
    null,
  );
  const [feedback, setFeedback] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [flight, setFlight] = useState("");
  const load = useCallback(
    async (signal?: AbortSignal, silent = false) => {
      if (!silent) setLoading(true);
      try {
        const data = await api<{ order: OrderDetailData }>(
          `/orders/${encodeURIComponent(id)}`,
          { signal },
        );
        if (!signal?.aborted) {
          setOrder(data.order);
          setError("");
        }
      } catch (error) {
        if (!signal?.aborted) setError(errorMessage(error));
      } finally {
        if (!signal?.aborted && !silent) setLoading(false);
      }
    },
    [id],
  );
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible")
        void load(controller.signal, true);
    }, 15000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load]);
  useEffect(() => {
    if (!order) return;
    const detail = order.detail ?? {};
    setStart(
      String(
        detail.checkin_date ?? detail.pickup_at ?? "",
      ).slice(0, 10),
    );
    setEnd(String(detail.checkout_date ?? detail.return_at ?? "").slice(0, 10));
  }, [order?.id]);
  async function requestAction(event: FormEvent) {
    event.preventDefault();
    if (!order || !action || busy) return;
    if (action === "update" && order.order_type !== "flight" && !start) {
      setError("请选择新的出行日期。");
      return;
    }
    if (
      action === "update" &&
      ["hotel", "car"].includes(order.order_type) &&
      (!end || end <= start)
    ) {
      setError("结束日期必须晚于开始日期。");
      return;
    }
    if (
      action === "update" &&
      order.order_type === "flight" &&
      (!Number.isInteger(Number(flight)) || Number(flight) <= 0)
    ) {
      setError("请填写有效的目标航班编号。");
      return;
    }
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      const body =
        action === "update"
          ? order.order_type === "flight"
            ? { new_flight_id: Number(flight) }
            : { start_date: start, end_date: end }
          : undefined;
      const data = await workspace.requestOrder(order.id, action, body);
      setFeedback(
        `已提交待确认操作，订单尚未变更。${data.feishu_instance_code ? "本次已创建飞书审批实例。" : "可在审批操作中核对并处理。"}`,
      );
      setAction(null);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  if (loading)
    return (
      <div className="content-page loading-panel">
        <Spinner label="正在读取订单详情" />
      </div>
    );
  if (!order)
    return (
      <div className="content-page">
        <Link className="back-link" href="/orders">
          <ArrowLeft size={16} aria-hidden="true" />
          返回我的订单
        </Link>
        <Notice>{error || "没有找到这份订单。"}</Notice>
        <button className="button secondary" onClick={() => void load()}>
          重新读取
        </button>
      </div>
    );
  const canCancel = [1, 2, 3].includes(
    order.status,
  );
  const blocked =
    busy ||
    workspace.busy ||
    workspace.loading ||
    Boolean(workspace.pending) ||
    !workspace.approvalsEnabled;
  return (
    <div className="content-page">
      <Link className="back-link" href="/orders">
        <ArrowLeft size={16} aria-hidden="true" />
        返回我的订单
      </Link>
      <PageHeader
        eyebrow={orderTypeLabels[order.order_type]}
        title="订单详情"
        description={order.order_no}
        actions={
          <button
            className="button secondary"
            disabled={busy}
            onClick={() => void load()}
          >
            <RefreshCw size={16} aria-hidden="true" />
            刷新详情
          </button>
        }
      />
      {error && <Notice>{error}</Notice>}
      {feedback && (
        <Notice kind="info">
          {feedback} <Link href="/actions">前往确认</Link>
        </Notice>
      )}
      <section className="panel order-overview">
        <div>
          <StatusBadge status={order.status} />
          <h2>{orderTypeLabels[order.order_type]}</h2>
          <p className="muted">
            <CalendarDays size={16} aria-hidden="true" />
            {dateTime(order.service_start_at)}
            {order.service_end_at ? ` — ${dateTime(order.service_end_at)}` : ""}
          </p>
        </div>
        <div className="order-total">
          <span>订单金额</span>
          <strong>{money(order.total_amount)}</strong>
          <small>创建于 {dateTime(order.created_time)}</small>
        </div>
      </section>
      <div className="order-detail-layout">
        <div className="stack">
          <section className="panel detail-panel">
            <h2>出行信息</h2>
            <dl className="detail-grid">
              {orderDetailRows(order).map(([label, value], index) => (
                <div key={`${label}-${index}`}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="panel detail-panel">
            <h2>订单时间</h2>
            <dl className="detail-grid">
              {[
                ["创建时间", order.created_time],
                ["更新时间", order.updated_time],
                ["确认时间", order.confirmed_time],
                ["取消时间", order.cancelled_time],
              ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{dateTime(value)}</dd></div>)}
            </dl>
          </section>
        </div>
        <aside className="panel order-operation-panel">
          <span className="service-icon blue">
            <ShieldCheck size={24} aria-hidden="true" />
          </span>
          <h2>订单操作</h2>
          <p className="muted">
            提交申请后需确认才会执行。预订和变更结果请在订单详情中核对。
          </p>
          <div className="stack">
            {order.status === 3 && (
              <>
                <button
                  className="button primary"
                  disabled={blocked}
                  onClick={() => {
                    setError("");
                    setAction("update");
                  }}
                >
                  {order.order_type === "flight"
                    ? "申请航班改签"
                    : "申请日期变更"}
                </button>
                {order.order_type === "flight" && (
                  <Link
                    href={`/travel?prompt=${encodeURIComponent(`请帮我查询订单 ${order.order_no} 的可改签航班，并先与我确认新的出行日期和航线。`)}`}
                    className="button secondary"
                  >
                    让助手协助改签
                    <ArrowUpRight size={16} aria-hidden="true" />
                  </Link>
                )}
              </>
            )}
            {canCancel && (
              <button
                className="button secondary danger-text"
                disabled={blocked}
                onClick={() => {
                  setError("");
                  setAction("cancel");
                }}
              >
                申请取消订单
              </button>
            )}
            {order.status === 4 && (
              <p className="muted">
                订单已取消，无法继续变更。可返回助手安排新的出行。
              </p>
            )}
          </div>
          {workspace.pending && (
            <Notice kind="warning">
              当前会话已有待确认操作。<Link href="/actions">先去处理</Link>
            </Notice>
          )}
          {!workspace.approvalsEnabled && !workspace.loading && (
            <p className="field-help">
              当前未启用敏感操作确认，暂不可提交申请。
            </p>
          )}
        </aside>
      </div>
      <Dialog
        open={action !== null}
        title={
          action === "cancel"
            ? "申请取消订单"
            : order.order_type === "flight"
              ? "申请航班改签"
              : "申请日期变更"
        }
        onClose={() => {
          if (!busy) setAction(null);
        }}
      >
        <form onSubmit={requestAction} className="stack">
          <p className="muted">
            订单 {order.order_no} ·{" "}
            {money(order.total_amount)}
          </p>
          {action === "update" ? (
            order.order_type === "flight" ? (
              <>
                <Notice kind="info">
                  如还未选定新航班，请先让助手查询。这里仅填写已从查询结果确认的航班编号，航班号（如
                  CA1234）不等同于此编号。
                </Notice>
                <details open>
                  <summary>已有目标航班编号</summary>
                  <label className="field">
                    目标航班编号
                    <input
                      type="number"
                      required
                      min="1"
                      step="1"
                      value={flight}
                      onChange={(event) => setFlight(event.target.value)}
                    />
                  </label>
                </details>
              </>
            ) : (
              <>
                <label className="field">
                  {order.order_type === "hotel"
                    ? "新入住日期"
                    : order.order_type === "car"
                      ? "新取车日期"
                      : "新出行日期"}
                  <input
                    type="date"
                    required
                    value={start}
                    onChange={(event) => setStart(event.target.value)}
                  />
                </label>
                {["hotel", "car"].includes(order.order_type) && (
                  <label className="field">
                    {order.order_type === "hotel" ? "新退房日期" : "新还车日期"}
                    <input
                      type="date"
                      required
                      min={start}
                      value={end}
                      onChange={(event) => setEnd(event.target.value)}
                    />
                  </label>
                )}
              </>
            )
          ) : (
            <Notice kind="warning">
              确认提交仅创建取消申请，批准后才会更新订单状态。
            </Notice>
          )}
          {error && <Notice>{error}</Notice>}
          <div className="card-actions">
            <button
              type="button"
              className="button secondary"
              disabled={busy}
              onClick={() => setAction(null)}
            >
              暂不提交
            </button>
            <button
              className={`button ${action === "cancel" ? "danger" : "primary"}`}
              disabled={busy || workspace.busy}
            >
              {busy ? <Spinner label="正在提交" /> : "提交待确认申请"}
            </button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
