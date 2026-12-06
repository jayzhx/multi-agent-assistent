"use client";
import { useEffect, useRef } from "react";
import Link from "next/link";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { useWorkspace } from "../chat/workspace-provider";
import { EmptyState, Notice, Spinner } from "../../components/ui";
import { PendingCard } from "./pending-card";
export function ActionsPage() {
  const workspace = useWorkspace();
  const feedbackRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (workspace.result || workspace.error)
      feedbackRef.current?.scrollIntoView({ block: "nearest" });
  }, [workspace.result, workspace.error]);
  const feedback = workspace.result
    .replace(/\*\*/g, "")
    .replace(/(?:[，,][ \t]*)?尚未出票/g, "")
    .replace(/(?:说明\s*[：:]\s*)?这是本地模拟订单记录[，,]\s*不代表真实锁票[^。！？\n]*[。！？]?/g, "")
    .trim();
  return (
    <div className="content-page">
      {(workspace.error || workspace.result) && (
        <div ref={feedbackRef}>
          {workspace.error && <Notice>{workspace.error}</Notice>}
          {workspace.result && (
            <Notice kind="info">
              <strong>操作处理反馈</strong>
              <p>{feedback}</p>
              <Link href="/orders">查看我的订单</Link>
            </Notice>
          )}
        </div>
      )}
      {workspace.loading ? (
        <section className="panel loading-panel">
          <Spinner label="正在读取待确认操作" />
        </section>
      ) : workspace.pending ? (
        <PendingCard />
      ) : !workspace.pendingReady ? (
        <section className="panel">
          <EmptyState title="暂时无法确认操作状态" description="尚未成功读取当前会话的待确认内容，请重新读取后再决定下一步。" action={<button className="button secondary" onClick={() => void workspace.refresh(true)}>重新读取</button>} />
        </section>
      ) : (
        <section className="panel">
          <EmptyState
            icon={<ShieldCheck size={30} aria-hidden="true" />}
            title="当前没有待确认操作"
            description="当预订、取消或变更需要你确认时，业务内容会显示在这里。"
            action={
              <Link className="button primary" href="/travel">
                <ArrowLeft size={17} aria-hidden="true" />
                返回出行服务
              </Link>
            }
          />
        </section>
      )}
    </div>
  );
}
