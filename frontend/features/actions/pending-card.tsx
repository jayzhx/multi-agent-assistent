"use client";
import { useEffect, useState } from "react";
import { Input } from "@base-ui/react/input";
import { Check, ShieldCheck, X } from "lucide-react";
import { useWorkspace } from "../chat/workspace-provider";
import { Dialog, Notice, Spinner } from "../../components/ui";
import { bookingTotal } from "../../lib/approval-dates";
import { dateTime } from "../../lib/format";

export function PendingCard() {
  const { pending, approvalsEnabled, busy, decide, updateBookingDates } = useWorkspace();
  const [decision, setDecision] = useState<"approve" | "reject" | null>(null);
  const [dateEdits, setDateEdits] = useState<Record<number, { start: string; end: string }>>({});
  const [savedRequest, setSavedRequest] = useState("");
  useEffect(() => {
    const requestId = String(pending?.request_id ?? "");
    if (requestId !== savedRequest) {
      setDateEdits({});
      setSavedRequest(requestId);
    }
  }, [pending?.request_id, savedRequest]);
  if (!pending) return null;
  const hasSummary = Boolean(
    pending.approval_details?.length || pending.approval_summary,
  );
  const editableDates = pending.approval_details?.map((detail, index) => {
    const meta = detail.editable_dates;
    if (!meta) return null;
    const edit = dateEdits[index] ?? { start: meta.start_date, end: meta.end_date };
    const total = bookingTotal(edit.start, edit.end, meta.unit_price);
    return { index, meta, edit, total, changed: edit.start !== meta.start_date || edit.end !== meta.end_date };
  }) ?? [];
  const hasUnsavedDates = editableDates.some((item) => item?.changed);
  const hasInvalidDates = editableDates.some((item) => item && !item.total);
  return (
    <>
      <section className="panel pending-card">
        <header className="section-heading">
          <div className="heading-with-icon">
            <span className="service-icon orange">
              <ShieldCheck size={23} aria-hidden="true" />
            </span>
            <div>
              <p className="eyebrow">请核对后再决定</p>
              <h2>出行操作确认</h2>
            </div>
          </div>
          <span className="badge warning">待你确认</span>
        </header>
        {pending.approval_details?.length ? (
          <div className="approval-sections">
            {pending.approval_details.map((detail, index) => {
              const editable = editableDates[index];
              const train = detail.action_type.includes("train");
              const title = detail.action_type === "book_train" ? "高铁票预订" : detail.title;
              const labelFor = (label: string) => label === "单价（酒店为每间每晚均价）"
                ? detail.action_type.includes("hotel") ? "单价（每间每晚）" : "单价（每人）"
                : train && label === "舱席" ? "座席" : train && label === "乘客" ? "乘车人" : label;
              const valueFor = (label: string, value: string) => {
                // 兼容调整前已生成并持久化的审批摘要。
                if (train && label === "订单性质") return "高铁票";
                if (/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(value)) return dateTime(value);
                if (!editable) return value;
                if (label === "入住" || label === "取车") return editable.edit.start;
                if (label === "退房" || label === "还车") return editable.edit.end;
                if (label === "住宿") return editable.total ? `${editable.total.duration}晚` : "请选择有效日期";
                if (label === "租期") return editable.total ? `${editable.total.duration}天` : "请选择有效日期";
                if (label === "预计金额") return editable.total
                  ? `人民币 ${editable.total.amount.toFixed(2)} 元`
                  : "请选择有效日期";
                return value;
              };
              return (
                <section key={`${detail.action_type}-${index}`}>
                  <div className="approval-section-heading">
                    <h3>{title}</h3>
                    <span>时间均为北京时间</span>
                  </div>
                  <dl className="detail-grid approval-detail-grid">
                    {detail.fields
                      .filter((field) => !/产品\s*ID|订单\s*ID|thread_id|session_id|tool_/i.test(field.label))
                      .sort((first, second) => Number(second.label === "所选产品") - Number(first.label === "所选产品"))
                      .map((field, fieldIndex) => (
                        <div key={`${field.label}-${fieldIndex}`} className={field.label === "所选产品" ? "approval-field-product"
                          : field.label === "总额" || field.label === "预计金额" ? "approval-field-total"
                          : editable && ["入住", "取车", "退房", "还车"].includes(field.label) ? "approval-field-date" : undefined}>
                          <dt>{labelFor(field.label)}</dt>
                          {editable && (field.label === "入住" || field.label === "取车") ? (
                            <dd>
                              <label className="sr-only" htmlFor={`approval-start-${index}-${fieldIndex}`}>{editable.meta.start_label}</label>
                              <Input id={`approval-start-${index}-${fieldIndex}`} type="date" value={editable.edit.start} disabled={busy} onChange={(event) => setDateEdits((current) => ({ ...current, [index]: { ...editable.edit, start: event.target.value } }))} />
                            </dd>
                          ) : editable && (field.label === "退房" || field.label === "还车") ? (
                            <dd>
                              <label className="sr-only" htmlFor={`approval-end-${index}-${fieldIndex}`}>{editable.meta.end_label}</label>
                              <Input id={`approval-end-${index}-${fieldIndex}`} type="date" min={editable.edit.start || undefined} value={editable.edit.end} disabled={busy} onChange={(event) => setDateEdits((current) => ({ ...current, [index]: { ...editable.edit, end: event.target.value } }))} />
                            </dd>
                          ) : (
                            <dd>{valueFor(field.label, field.value)}</dd>
                          )}
                        </div>
                      ))}
                  </dl>
                  {editable && (editable.changed || !editable.total) && (
                    <div className="approval-date-actions">
                      <p className="muted" role="status">{editable.total ? "日期尚未保存，请更新审批后再批准；已发出的飞书审批会撤销并重新提交。" : "请选择有效日期，结束日期必须晚于开始日期。"}</p>
                      <button className="button secondary" disabled={busy || !approvalsEnabled || !editable.total} onClick={() => void updateBookingDates(index, editable.edit.start, editable.edit.end)}>
                        更新日期并重新审批
                      </button>
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        ) : (
          <p className="approval-summary">
            {pending.approval_summary ||
              "业务摘要暂不可用。请先返回助手核对内容，再批准执行。"}
          </p>
        )}
        <Notice kind="warning">
          批准后，系统将尝试执行上述操作。订单是否完成，以实际处理结果为准；飞书侧的处理结果也会同步回平台。
        </Notice>
        <div className="card-actions">
          <button
            className="button secondary"
            disabled={busy || !approvalsEnabled}
            onClick={() => setDecision("reject")}
          >
            <X size={17} aria-hidden="true" />
            拒绝操作
          </button>
          <button
            className="button primary"
            disabled={busy || !approvalsEnabled || !hasSummary || hasUnsavedDates || hasInvalidDates}
            onClick={() => setDecision("approve")}
          >
            {busy ? (
              <Spinner label="处理中" />
            ) : (
              <>
                <Check size={17} aria-hidden="true" />
                批准执行
              </>
            )}
          </button>
        </div>
        {!approvalsEnabled && (
          <p className="muted">当前未启用确认功能，操作不可执行。</p>
        )}
      </section>
      <Dialog
        open={decision !== null}
        title={
          decision === "approve" ? "确认批准这项操作？" : "确认拒绝这项操作？"
        }
        onClose={() => {
          if (!busy) setDecision(null);
        }}
      >
        <p className="dialog-copy">
          {decision === "approve"
            ? "请确认已核对旅客、行程日期与金额。批准后系统将执行待处理业务。"
            : "拒绝后本次待处理业务将不再执行，已有订单以实际状态为准。"}
        </p>
        <div className="card-actions">
          <button
            className="button secondary"
            onClick={() => setDecision(null)}
            disabled={busy}
          >
            返回核对
          </button>
          <button
            className={`button ${decision === "reject" ? "danger" : "primary"}`}
            disabled={busy}
            onClick={() => {
              if (decision) {
                void decide(decision);
                setDecision(null);
              }
            }}
          >
            确认{decision === "approve" ? "批准" : "拒绝"}
          </button>
        </div>
      </Dialog>
    </>
  );
}
