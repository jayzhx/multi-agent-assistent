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
  statusLabel,
  textValue,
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

function detailRows(order: OrderDetailData): [string, string][] {
  const detail = order.detail ?? {};
  if (order.order_type === "flight")
    return order.segments
      .flatMap(
        (segment, index) =>
          [
            [
              `航段 ${index + 1}`,
              `${textValue(segment.departure_airport)} → ${textValue(segment.arrival_airport)}`,
            ],
            ["航班号", textValue(segment.flight_no)],
            ["起飞时间", dateTime(segment.departure_at)],
            ["到达时间", dateTime(segment.arrival_at)],
          ] as [string, string][],
      )
      .concat([
        [
          "乘机人",
          order.passengers
            .map((person) => textValue(person.passenger_name))
            .join("、") || "暂未提供",
        ],
      ]);
  if (order.order_type === "hotel")
    return [
      ["酒店", textValue(detail.hotel_name)],
      ["房型", textValue(detail.room_type)],
      ["入住日期", textValue(detail.checkin_date)],
      ["退房日期", textValue(detail.checkout_date)],
      ["入住人", textValue(detail.guest_names)],
    ];
  if (order.order_type === "car")
    return [
      ["车辆", textValue(detail.product_name)],
      ["驾驶人", textValue(detail.driver_name)],
      ["取车地点", textValue(detail.pickup_location)],
      ["还车地点", textValue(detail.return_location)],
      ["取车时间", dateTime(detail.pickup_at)],
      ["还车时间", dateTime(detail.return_at)],
    ];
  return [
    ["行程", textValue(detail.product_name)],
    ["出行日期", textValue(detail.visit_date)],
    ["参与人数", textValue(detail.participant_count)],
  ];
}
export function OrderDetail({ id }: { id: string }) {
  const workspace = useWorkspace();
  const [order, setOrder] = useState<OrderDetailData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<"cancel" | "update" | "retry" | null>(
    null,
  );
  const [feedback, setFeedback] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [flight, setFlight] = useState("");
  const [count, setCount] = useState("1");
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
        detail.checkin_date ?? detail.pickup_at ?? detail.visit_date ?? "",
      ).slice(0, 10),
    );
    setEnd(String(detail.checkout_date ?? detail.return_at ?? "").slice(0, 10));
    setCount(String(detail.participant_count ?? 1));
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
            : order.order_type === "trip"
              ? { start_date: start, participant_count: Number(count) }
              : { start_date: start, end_date: end }
          : undefined;
      const data = await workspace.requestOrder(order.id, action, body);
      setFeedback(
        `已提交待确认操作，订单尚未变更。${data.feishu_instance_code ? "本次已创建飞书审批实例。" : "可在待确认操作中核对并处理。"}`,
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
  const canCancel = ["pending", "processing", "confirmed"].includes(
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
          <strong>{money(order.total_amount_minor, order.currency)}</strong>
          <small>创建于 {dateTime(order.created_at)}</small>
        </div>
      </section>
      <div className="order-detail-layout">
        <div className="stack">
          <section className="panel detail-panel">
            <h2>出行信息</h2>
            <dl className="detail-grid">
              {detailRows(order).map(([label, value], index) => (
                <div key={`${label}-${index}`}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
              <div>
                <dt>供应商</dt>
                <dd>{order.supplier_name}</dd>
              </div>
              <div>
                <dt>供应商确认号</dt>
                <dd>{order.supplier_confirmation_no || "尚未返回确认号"}</dd>
              </div>
            </dl>
          </section>
          <section className="panel detail-panel">
            <h2>状态历史</h2>
            {order.status_history.length ? (
              <ol className="timeline">
                {order.status_history.map((history, index) => (
                  <li key={`${history.created_at}-${index}`}>
                    <span className="timeline-point" aria-hidden="true" />
                    <div>
                      <strong>{statusLabel(history.to_status)}</strong>
                      <p>{history.reason || "订单状态更新"}</p>
                      <time>{dateTime(history.created_at)}</time>
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted">暂时没有状态变更记录。</p>
            )}
          </section>
          <details className="panel supplier-record">
            <summary>
              供应商执行记录{" "}
              <span className="muted">{order.supplier_attempts.length} 条</span>
            </summary>
            {order.supplier_attempts.length ? (
              order.supplier_attempts.map((attempt, index) => (
                <div className="supplier-entry" key={index}>
                  <div>
                    <strong>
                      {(
                        {
                          book: "下单",
                          cancel: "取消",
                          update: "变更",
                          retry: "重试",
                        } as Record<string, string>
                      )[attempt.operation] ?? "业务执行"}
                    </strong>
                    <StatusBadge status={attempt.status} />
                  </div>
                  <p>
                    {attempt.error_message ||
                      (attempt.status === "succeeded"
                        ? "供应商已返回处理结果。"
                        : "请以最新处理状态为准。")}
                  </p>
                  <small>
                    {dateTime(attempt.completed_at || attempt.created_at)}
                  </small>
                </div>
              ))
            ) : (
              <p className="muted">暂无供应商执行记录。</p>
            )}
          </details>
        </div>
        <aside className="panel order-operation-panel">
          <span className="service-icon blue">
            <ShieldCheck size={24} aria-hidden="true" />
          </span>
          <h2>管理这份订单</h2>
          <p className="muted">
            申请提交后，需要确认才会执行。实际结果将更新到订单中。
          </p>
          <div className="stack">
            {order.status === "confirmed" && (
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
                    href={`/?prompt=${encodeURIComponent(`请帮我查询订单 ${order.order_no} 的可改签航班，并先与我确认新的出行日期和航线。`)}`}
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
            {order.status === "failed" && (
              <button
                className="button primary"
                disabled={blocked}
                onClick={() => {
                  setError("");
                  setAction("retry");
                }}
              >
                申请重新下单
              </button>
            )}
            {order.status === "cancelled" && (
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
            : action === "retry"
              ? "申请重试下单"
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
            {money(order.total_amount_minor, order.currency)}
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
                {order.order_type === "trip" && (
                  <label className="field">
                    参与人数
                    <input
                      type="number"
                      min="1"
                      step="1"
                      required
                      value={count}
                      onChange={(event) => setCount(event.target.value)}
                    />
                  </label>
                )}
              </>
            )
          ) : (
            <Notice kind="warning">
              {action === "cancel"
                ? "取消可能受供应商退改规则约束。确认提交仅创建申请，批准后才会尝试取消。"
                : "将为失败订单创建重试申请，批准后重新向供应商下单。请先核对现有订单，避免重复预订。"}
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
