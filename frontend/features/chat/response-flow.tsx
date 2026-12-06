"use client";

import { Brain, Check, ChevronDown, Circle, LoaderCircle, ShieldCheck, TriangleAlert } from "lucide-react";
import type { FlowStep } from "../../lib/types";

export function ResponseFlow({ steps, streaming, failed }: { steps: FlowStep[]; streaming?: boolean; failed?: boolean }) {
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
