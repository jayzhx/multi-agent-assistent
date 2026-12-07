"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { Pagination as AntPagination } from "antd";
import {
  AlertCircle,
  Inbox,
  LoaderCircle,
  X,
} from "lucide-react";
import { statusLabel } from "../lib/format";

export function Spinner({ label = "正在加载" }: { label?: string }) {
  return (
    <span className="loading-label" role="status">
      <LoaderCircle className="spin" size={18} aria-hidden="true" />
      {label}
    </span>
  );
}
export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <header className="page-header">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 className="page-title">{title}</h1>
        {description && <p className="page-description">{description}</p>}
      </div>
      {actions && <div className="header-actions">{actions}</div>}
    </header>
  );
}
export function Notice({
  children,
  kind = "error",
}: {
  children: ReactNode;
  kind?: "error" | "warning" | "success" | "info";
}) {
  return (
    <div
      className={`notice ${kind}`}
      role={kind === "error" ? "alert" : "status"}
    >
      <AlertCircle size={18} aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}
export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string;
  description: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">
        {icon ?? <Inbox size={28} aria-hidden="true" />}
      </span>
      <h2>{title}</h2>
      <p>{description}</p>
      {action}
    </div>
  );
}
export function StatusBadge({ status }: { status: string | number }) {
  const tone = [3, "confirmed", "succeeded", "approved"].includes(status)
    ? "success"
    : [5, "failed", "rejected"].includes(status)
      ? "danger"
      : [1, 2, "pending", "processing"].includes(status)
        ? "warning"
        : "neutral";
  return (
    <span className={`badge ${tone}`}>
      <span className="status-dot" aria-hidden="true" />
      {statusLabel(status)}
    </span>
  );
}
export function Pagination({
  page,
  pageSize,
  total,
  busy,
  onChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  busy?: boolean;
  onChange: (page: number) => void;
}) {
  return (
    <nav className="pagination" aria-label="列表分页">
      <span>共 {total} 条记录</span>
      <AntPagination current={page} pageSize={pageSize} total={total} disabled={busy}
        showSizeChanger={false} responsive onChange={onChange} />
    </nav>
  );
}
export function Dialog({
  open,
  title,
  children,
  onClose,
  className,
}: {
  open: boolean;
  title: string;
  children: ReactNode;
  onClose: () => void;
  className?: string;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!open || !dialog) return;
    const previous = document.activeElement as HTMLElement | null;
    dialog.showModal();
    return () => {
      dialog.close();
      previous?.focus();
    };
  }, [open]);
  return (
    <dialog
      ref={dialogRef}
      className={className ? `dialog ${className}` : "dialog"}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        closeRef.current();
      }}
    >
      <div className="dialog-heading">
        <h2 id={titleId}>{title}</h2>
        <button
          className="button icon-button secondary"
          aria-label="关闭对话框"
          onClick={onClose}
        >
          <X size={20} aria-hidden="true" />
        </button>
      </div>
      {children}
    </dialog>
  );
}
