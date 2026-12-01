"use client";
import Link from "next/link";
import { ArrowLeft, RefreshCw, ShieldCheck } from "lucide-react";
import { useWorkspace } from "../chat/workspace-provider";
import { ExecutionLog } from "../chat/execution-log";
import { EmptyState, Notice, PageHeader, Spinner } from "../../components/ui";
import { PendingCard } from "./pending-card";
export function ActionsPage() {
  const workspace = useWorkspace();
  return (
    <div className="content-page">
      <PageHeader
        eyebrow="每一次确认，都心中有数"
        title="待确认操作"
        description="查看并处理当前会话的敏感操作。其他会话的操作，请切换会话后查看。"
        actions={
          <button
            className="button secondary"
            disabled={workspace.busy || workspace.loading}
            onClick={() => void workspace.refresh(true)}
          >
            <RefreshCw size={17} aria-hidden="true" />
            刷新状态
          </button>
        }
      />
      {workspace.error && <Notice>{workspace.error}</Notice>}
      {workspace.result && (
        <Notice kind="info">
          <strong>操作处理反馈</strong>
          <p>{workspace.result}</p>
          <Link href="/orders">查看订单实际状态</Link>
        </Notice>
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
              <Link className="button primary" href="/">
                <ArrowLeft size={17} aria-hidden="true" />
                返回出行助手
              </Link>
            }
          />
        </section>
      )}
      <section className="panel record-panel">
        <h2>当前会话执行记录</h2>
        <p className="muted">用于核对最近的处理过程，系统技术信息默认收起。</p>
        <ExecutionLog />
      </section>
    </div>
  );
}
