"use client";
import { useState } from "react";
import { Check, ShieldCheck, X } from "lucide-react";
import { useWorkspace } from "../chat/workspace-provider";
import { Dialog, Notice, Spinner } from "../../components/ui";

export function PendingCard() {
  const { pending, approvalsEnabled, busy, decide } = useWorkspace();
  const [decision, setDecision] = useState<"approve" | "reject" | null>(null);
  if (!pending) return null;
  const hasSummary = Boolean(
    pending.approval_details?.length || pending.approval_summary,
  );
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
            {pending.approval_details.map((detail, index) => (
              <section key={`${detail.action_type}-${index}`}>
                <h3>{detail.title}</h3>
                <dl className="detail-grid">
                  {detail.fields.filter((field) => !/产品\s*ID|订单\s*ID|thread_id|session_id|tool_/i.test(field.label)).map((field, index) => (
                    <div key={`${field.label}-${index}`}>
                      <dt>{field.label}</dt>
                      <dd>{field.value}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            ))}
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
            disabled={busy || !approvalsEnabled || !hasSummary}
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
