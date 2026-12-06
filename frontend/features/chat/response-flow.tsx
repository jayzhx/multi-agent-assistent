"use client";

import { useEffect, useState } from "react";
import { Brain, Check, ChevronDown, Circle, Clock3, LoaderCircle, ShieldCheck, TriangleAlert } from "lucide-react";
import type { FlowStep } from "../../lib/types";

export function ResponseFlow({ steps, streaming, failed, startedAt, completedAt }: {
  steps: FlowStep[]; streaming?: boolean; failed?: boolean; startedAt?: number; completedAt?: number;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!streaming || startedAt == null) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [streaming, startedAt]);
  const elapsed = Math.max(0, Math.floor(((completedAt ?? (streaming ? now : startedAt ?? now)) - (startedAt ?? now)) / 1000));
  const duration = elapsed < 60 ? `${elapsed}s` : `${Math.floor(elapsed / 60)}min${elapsed % 60}s`;
  // 同名步骤只展示一次，保留首次位置并使用最近一次调用的状态。
  const displaySteps = [...new Map(steps.map((step) => [step.title, step])).values()];
  const active = [...displaySteps].reverse().find((step) => step.status === "running");
  const waiting = displaySteps.find((step) => step.status === "waiting");
  const summary = failed ? "连接中断，请核对处理结果" : waiting ? waiting.title : streaming ? active?.title || "正在整理回复…" : `已完成 ${displaySteps.length} 个处理步骤`;
  return (
    <details className="response-flow">
      <summary>
        <Brain size={17} aria-hidden="true" />
        <span className="flow-label">{streaming ? "正在处理" : "处理流程"}</span>
        <ChevronDown className="flow-chevron" size={15} aria-hidden="true" />
        <span className="flow-summary" role="status">{summary}</span>
        {startedAt != null && <span className="flow-timing" role="timer" aria-live="off" aria-label={`${streaming ? "已用时间" : "处理耗时"} ${duration}`}>
          <Clock3 size={13} aria-hidden="true" />{`${streaming ? "已用" : "耗时"} ${duration}`}
        </span>}
        {streaming && <LoaderCircle className="flow-spinner" size={15} aria-hidden="true" />}
      </summary>
      <div className="flow-body">
        <p className="flow-caption">本轮处理进度与服务调用摘要</p>
        {displaySteps.length ? <ol className="flow-steps">
          {displaySteps.map((step) => {
            const Icon = step.status === "failed" ? TriangleAlert : step.status === "waiting" ? ShieldCheck : step.status === "completed" ? Check : Circle;
            return <li key={step.title} className={`flow-step ${step.status}`}>
              <span className="flow-step-icon"><Icon size={13} aria-hidden="true" /></span>
              <span>{step.title}</span>
              <small>{step.status === "failed" ? "结果待核对" : step.status === "waiting" ? "待确认" : step.status === "completed" ? "已完成" : "进行中"}</small>
            </li>;
          })}
        </ol> : <p className="muted">正在建立连接，流程开始后会实时显示。</p>}
      </div>
    </details>
  );
}
