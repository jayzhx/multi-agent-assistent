"use client";

import { Form, FormItem, Input, TextArea } from "../../components/form";
import { Checkbox } from "antd";

import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, errorMessage } from "../../lib/api";
import { adminCellLabel, dateTime, money, orderTypeLabels } from "../../lib/format";
import { useAdminCanLeave, useAdminDraft } from "./admin-shell";
import { StatusBadge } from "../../components/ui";
import { Select } from "../../components/select";
import { ArrowUpRight, BookOpen, Bot, ChevronLeft, ChevronRight, FileText, Inbox, LayoutGrid, List, Plug, RefreshCw, Search } from "lucide-react";
import { adminStatus } from "./admin-presentation";

export type AdminItem = { id: string | number; [key: string]: unknown };
export type ListResult = { items: AdminItem[]; pagination?: { total: number; page: number; page_size: number } };
export type Filters = Record<string, string>;
export type FieldSpec = {
  name: string; label: string; type?: "text" | "textarea" | "password" | "url" | "json" | "ids" | "checkbox" | "select" | "number" | "date";
  required?: boolean; options?: [string, string][]; help?: string; readOnly?: boolean;
};

export function useAdminData<T>(path: string | null, refreshKey = 0) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const reload = useCallback(() => setRevision(value => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError("");
    if (!path) { setLoading(false); return; }
    setLoading(true);
    api<T>(path, { signal: controller.signal }).then(value => {
      if (!controller.signal.aborted) setData(value);
    }).catch(error => {
      if (!controller.signal.aborted) setError(errorMessage(error));
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [path, revision, refreshKey]);
  return { data, loading, error, reload };
}

export function useAdminAction() {
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  async function run(action: () => Promise<unknown>, success = "操作成功。") {
    if (locked.current) return;
    locked.current = true;
    setBusy(true); setMessage(""); setFailed(false);
    try {
      const result = await action();
      setMessage(success);
      return result;
    } catch (error) { setMessage(errorMessage(error)); setFailed(true); }
    finally { locked.current = false; setBusy(false); }
  }
  return { busy, run, clear: () => setMessage(""), feedback: message ? <p role={failed ? "alert" : "status"} className={"notice " + (failed ? "error" : "success")}>{message}</p> : null };
}

export function formatValue(value: unknown): string {
  if (value === undefined || value === null || value === "") return "—";
  if (typeof value === "boolean") return value ? "已启用" : "已停用";
  if (Array.isArray(value)) return value.map(formatValue).join(", ") || "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function JsonDetail({ value, title = "详情" }: { value: unknown; title?: string }) {
  return <div className="admin-detail-block"><h3>{title}</h3><pre className="admin-json">{JSON.stringify(value, null, 2)}</pre></div>;
}

function AdminValue({ item, column }: { item: AdminItem; column: string }) {
  const value = item[column];
  if (column === "order_type") return orderTypeLabels[String(value)] ?? formatValue(value);
  if (column === "total_amount" && value != null && Number.isFinite(Number(value))) return money(Number(value));
  if (column === "status" && item.order_type) return <StatusBadge status={value as string | number} />;
  if (["enabled", "status", "runtime_status"].includes(column) || column === "result" && (typeof value === "string" || typeof value === "boolean")) {
    const status = adminStatus(column === "status" && item.username ? value === 1 ? true : value === 2 ? false : value : value);
    return <span className={`badge admin-status ${status.tone}`}><span className="status-dot" aria-hidden="true" />{status.label}</span>;
  }
  if (column === "roles") return <span className={`badge admin-role ${value === 1 ? "admin-role-manager" : "neutral"}`}>{formatValue(adminCellLabel(item, column))}</span>;
  if (value && /(?:_time|_at|last_checked)$/.test(column) && typeof value === "string") return <time dateTime={value} title={value}>{dateTime(value)}</time>;
  return formatValue(adminCellLabel(item, column));
}

function EmptyRecords() {
  return <div className="admin-data-empty"><span className="admin-data-empty-icon"><Inbox size={25} aria-hidden="true" /></span>
    <strong>暂无符合条件的数据</strong><p>可调整筛选条件，或在添加记录后刷新列表。</p></div>;
}

export function DataTable({ items, columns, onSelect, selectedId, label }: {
  items: AdminItem[]; columns: [string, string][]; onSelect?: (item: AdminItem) => void; selectedId?: string | number | null; label: string;
}) {
  const canLeave = useAdminCanLeave();
  return <div className="table-wrap admin-table-wrap" role="region" aria-label={label} tabIndex={0}>
    <table className="data-table admin-table" aria-label={label}>
      <thead><tr>{columns.map(([key, label]) => <th scope="col" key={key} className={key === "total_amount" || /_count$/.test(key) ? "admin-cell-number" : undefined}>{label}</th>)}{onSelect && <th scope="col" className="admin-cell-action">操作</th>}</tr></thead>
      <tbody>{items.map(item => <tr key={item.id} aria-selected={item.id === selectedId}>
        {columns.map(([key]) => <td key={key} className={key === "total_amount" || /_count$/.test(key) ? "admin-cell-number" : key === "id" || /_id$/.test(key) ? "admin-cell-id" : /(?:_time|_at|last_checked)$/.test(key) ? "admin-cell-date" : undefined}>
          {key === "username" ? <span className="admin-user-cell"><span className="admin-user-avatar" aria-hidden="true">{formatValue(item[key]).slice(0, 1).toUpperCase()}</span><span>{formatValue(item[key])}</span></span> : <AdminValue item={item} column={key} />}
        </td>)}
        {onSelect && <td className="admin-cell-action"><button type="button" className="button secondary small admin-detail-button" aria-label={`查看${formatValue(item.name ?? item.username ?? item.order_no ?? item.id)}详情`} onClick={() => { if (item.id === selectedId || canLeave()) onSelect(item); }}>查看<ArrowUpRight size={14} aria-hidden="true" /></button></td>}
      </tr>)}</tbody>
    </table>
    {!items.length && <EmptyRecords />}
  </div>;
}

export function Field({ spec, defaultValue }: { spec: FieldSpec; defaultValue?: unknown }) {
  const id = useId();
  const value = spec.type === "json" ? JSON.stringify(defaultValue ?? {}, null, 2)
    : spec.type === "ids" ? (Array.isArray(defaultValue) ? defaultValue.join(", ") : "")
    : spec.type === "password" ? "" : String(defaultValue ?? "");
  const common = { id, name: spec.name, required: spec.required, readOnly: spec.readOnly, "aria-describedby": spec.help ? id + "-help" : undefined };
  return <FormItem className="admin-field" label={spec.label} htmlFor={id} required={spec.required}
    extra={spec.help ? <small id={id + "-help"}>{spec.help}</small> : undefined}>
    {spec.type === "checkbox" ? <Checkbox {...common} disabled={spec.readOnly} defaultChecked={Boolean(defaultValue)} />
      : spec.type === "select" ? <Select {...common} defaultValue={value}>{spec.options?.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</Select>
      : spec.type === "textarea" || spec.type === "json" ? <TextArea {...common} rows={spec.type === "json" ? 6 : 4} defaultValue={value} />
      : <Input {...common} type={spec.type === "ids" ? "text" : spec.type ?? "text"} defaultValue={value} autoComplete={spec.type === "password" ? "new-password" : undefined} />}
  </FormItem>;
}

export function AdminForm({ label, fields, item = {}, onSave, submitLabel = "保存配置", children, actions }: {
  label: string; fields: FieldSpec[]; item?: Record<string, unknown>; onSave: (data: Record<string, unknown>) => Promise<void>; submitLabel?: string; children?: ReactNode; actions?: ReactNode;
}) {
  const markDirty = useAdminDraft(label);
  const action = useAdminAction();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    await action.run(async () => {
      const data: Record<string, unknown> = {};
      for (const field of fields) {
        if (field.readOnly) continue;
        const value = String(form.get(field.name) ?? "");
        if (field.type === "json") {
          let parsed;
          try { parsed = JSON.parse(value); } catch { throw new Error(field.label + "必须是合法 JSON 对象。"); }
          if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error(field.label + "必须是 JSON 对象。");
          data[field.name] = parsed;
        } else if (field.type === "checkbox") data[field.name] = form.has(field.name);
        else if (field.type === "ids") data[field.name] = value.split(/[,，]/).map(value => value.trim()).filter(Boolean);
        else if (field.type === "number") data[field.name] = value ? Number(value) : undefined;
        else if (field.type === "password") { if (value) data[field.name] = value; }
        else data[field.name] = value;
      }
      await onSave(data);
      markDirty(false);
      // 保存成功后清空凭据输入框，防止内存中的表单长期保留密钥。
      element.querySelectorAll<HTMLInputElement>('input[type="password"]').forEach(input => input.value = "");
    });
  }
  return <Form aria-label={label} className="stack" onSubmit={submit} onChange={() => markDirty()}>
    <div className="admin-form-fields">{fields.map(spec => <Field key={spec.name} spec={spec} defaultValue={item[spec.name]} />)}</div>
    {children}{action.feedback}<div className="admin-form-actions"><button className="button primary admin-save-button" type="submit" disabled={action.busy}>{action.busy ? "处理中…" : submitLabel}</button>{actions}</div>
  </Form>;
}

export function ListPanel({ path, columns, filters = [], onSelect, selectedId, title, refreshKey = 0, resource }: {
  path: string; columns: [string, string][]; filters?: FieldSpec[]; onSelect?: (item: AdminItem) => void; selectedId?: string | number | null; title: string; refreshKey?: number; resource?: "knowledge" | "mcp" | "agents";
}) {
  const [query, setQuery] = useState<Filters>({});
  const [page, setPage] = useState(1);
  const [view, setView] = useState<"cards" | "table">(resource ? "cards" : "table");
  const canLeave = useAdminCanLeave();
  const params = new URLSearchParams({ ...query, page: String(page), page_size: "20" });
  const state = useAdminData<ListResult>(path + (path.includes("?") ? "&" : "?") + params, refreshKey);
  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setPage(1);
    setQuery(Object.fromEntries(Array.from(new FormData(event.currentTarget).entries()).filter(([, value]) => value !== "")) as Filters);
  }
  const total = state.data?.pagination?.total ?? 0;
  const ResourceIcon = resource === "knowledge" ? BookOpen : resource === "agents" ? Bot : Plug;
  return <div className="stack admin-list-content">
    <div className="admin-list-toolbar">{!!filters.length && <Form className="admin-filter-fields" aria-label={title + "筛选"} onSubmit={search} onReset={() => { setQuery({}); setPage(1); }}>
      {filters.map(spec => <Field key={spec.name} spec={spec} />)}
      <div className="admin-filter-actions"><button className="button secondary" type="submit"><Search size={16} aria-hidden="true" />查询</button><button className="button secondary admin-reset-button" type="reset">重置</button></div>
    </Form>}{resource && <div className="admin-view-switch" role="group" aria-label={title + "展示方式"}><button type="button" className="button icon-button" aria-label="卡片视图" aria-pressed={view === "cards"} onClick={() => setView("cards")}><LayoutGrid size={16} aria-hidden="true" /></button><button type="button" className="button icon-button" aria-label="列表视图" aria-pressed={view === "table"} onClick={() => setView("table")}><List size={16} aria-hidden="true" /></button></div>}</div>
    {state.error && <p className="notice error" role="alert">{state.error}</p>}
    {state.loading ? <p role="status" className="admin-list-loading">正在加载…</p> : state.data && (resource && view === "cards" ? state.data.items.length ? <div className="admin-resource-grid">{state.data.items.map(item => <article className="admin-resource-card" key={item.id} data-selected={item.id === selectedId}>
      <div className="admin-resource-heading"><span className="admin-resource-icon"><ResourceIcon size={22} aria-hidden="true" /></span><AdminValue item={item} column={resource === "knowledge" ? "status" : "enabled"} /></div>
      <h3>{formatValue(item.name)}</h3><p className="admin-resource-description">{formatValue(resource === "mcp" ? item.url : resource === "agents" ? item.model_id ? `模型服务 ID：${formatValue(item.model_id)}` : "尚未配置模型服务" : item.description)}</p>
      <div className="admin-resource-meta">{resource === "knowledge" ? <span><FileText size={14} aria-hidden="true" />{formatValue(item.document_count)} 份文档</span> : resource === "agents" ? <span>{Array.isArray(item.tool_ids) ? item.tool_ids.length : "—"} 个工具</span> : <span>{formatValue(item.transport)}</span>}
        {resource === "mcp" && <AdminValue item={item} column="runtime_status" />}
        {onSelect && <button className="button secondary small admin-detail-button" type="button" aria-label={`查看${formatValue(item.name)}详情`} onClick={() => { if (item.id === selectedId || canLeave()) onSelect(item); }}>管理<ArrowUpRight size={14} aria-hidden="true" /></button>}</div>
    </article>)}</div> : <EmptyRecords /> : <DataTable items={state.data.items} columns={columns} label={title} onSelect={onSelect} selectedId={selectedId} />)}
    <div className="admin-list-footer"><div className="admin-list-summary"><button type="button" className="button secondary small" disabled={state.loading} onClick={state.reload}><RefreshCw size={14} aria-hidden="true" />刷新列表</button>
      {state.data?.pagination && <span>共 {total} 条记录</span>}</div>
      {state.data?.pagination && <nav className="admin-list-pagination" aria-label={title + "分页"}><button type="button" className="button secondary small" disabled={page <= 1 || state.loading} onClick={() => setPage(value => value - 1)} aria-label="上一页"><ChevronLeft size={16} aria-hidden="true" /></button><span>第 {page} / {Math.max(1, Math.ceil(total / 20))} 页</span><button type="button" className="button secondary small" disabled={page * 20 >= total || state.loading} onClick={() => setPage(value => value + 1)} aria-label="下一页"><ChevronRight size={16} aria-hidden="true" /></button></nav>}
    </div>
  </div>;
}

export const activeOptions: [string, string][] = [["active", "已启用"], ["disabled", "已停用"]];
export const enabledFilter: FieldSpec = { name: "enabled", label: "启用状态", type: "select", options: [["", "全部状态"], ["true", "已启用"], ["false", "已停用"]] };
export const keywordFilter: FieldSpec = { name: "q", label: "关键词" };
export const dateFilters: FieldSpec[] = [{ name: "date_from", label: "起始日期", type: "date" }, { name: "date_to", label: "结束日期", type: "date" }];
export async function save(path: string, data: Record<string, unknown>, method = "PUT") {
  return api<{ item: AdminItem }>(path, { method, body: JSON.stringify(data) });
}
