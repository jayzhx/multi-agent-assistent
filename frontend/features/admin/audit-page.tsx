"use client";

import { useState, type FormEvent } from "react";
import { CheckCircle2, ChevronLeft, ChevronRight, Clock3, ListChecks, RefreshCw, Search, XCircle } from "lucide-react";
import { Form, Input } from "../../components/form";
import { Select } from "../../components/select";
import { auditDateRange, auditModules, auditRangeError, auditRow, auditTime } from "../../lib/audit";
import { AdminDrawer, Panel } from "./admin-ui";
import { DataTable, JsonDetail, useAdminData, type AdminItem } from "./admin-data";

type AuditFilters = { date_from: string; date_to: string; q: string; target_type: string; result: string };
type AuditResult = { items: AdminItem[]; pagination: { total: number; page: number; page_size: number };
  summary: { total: number; success: number; failed: number } };
const presets: [number | null, string][] = [[1, "今天"], [7, "最近 7 天"], [30, "最近 30 天"], [null, "全部时间"]];
const columns: [string, string][] = [["time_label", "操作时间"], ["actor_label", "操作者"], ["module_label", "所属模块"],
  ["operation_label", "操作内容"], ["target_id", "操作对象 ID"], ["result", "执行结果"]];

function initialFilters(): AuditFilters {
  return { ...auditDateRange(7), q: "", target_type: "", result: "" };
}

export function AuditPage() {
  const [filters, setFilters] = useState(initialFilters);
  const [query, setQuery] = useState(filters);
  const [preset, setPreset] = useState<number | null | "custom">(7);
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const params = new URLSearchParams({ ...Object.fromEntries(Object.entries(query).filter(([, value]) => value !== "")), page: String(page), page_size: "20" });
  const state = useAdminData<AuditResult>(`/admin/audit?${params}`);
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/audit/${selected.id}` : null);
  const rangeError = auditRangeError(filters);
  const total = state.data?.pagination.total ?? 0;
  const event = detail.data?.item;
  const eventDetails = event?.details as Record<string, unknown> | undefined;
  const eventRow = event ? auditRow(event) : null;
  const failure = eventDetails?.error || eventDetails?.error_message || (eventDetails?.after_data as Record<string, unknown> | undefined)?.last_error;

  function apply(next: AuditFilters) { setQuery(next); setPage(1); setSelected(null); }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!rangeError) apply({ ...filters, q: filters.q.trim() });
  }
  function reset() { const next = initialFilters(); setFilters(next); setPreset(7); apply(next); }

  return <div className="admin-page-stack admin-audit-page">
    <div className="audit-summary" aria-label="当前筛选操作统计" aria-busy={state.loading}>
      {([['total', '操作总数', ListChecks], ['success', '执行成功', CheckCircle2], ['failed', '执行失败', XCircle]] as const).map(([key, label, Icon]) =>
        <div className={`audit-summary-item audit-summary-${key}`} key={key}><span className="audit-summary-icon"><Icon size={20} aria-hidden="true" /></span>
          <div><span>{label}</span><strong>{state.data ? state.data.summary[key].toLocaleString() : "—"}</strong></div><small>当前筛选范围</small></div>)}
    </div>
    <Panel title="系统操作日志" description="查看每位用户的路线规划、方案生成、助手与工具调用，以及执行结果和报错详情。"
      actions={<span className="audit-timezone"><Clock3 size={14} aria-hidden="true" />北京时间 · UTC+8</span>}>
      <div className="audit-range-bar"><div className="audit-presets" role="group" aria-label="快捷时间范围">
        {presets.map(([days, label]) => <button key={String(days)} type="button" className="button secondary small" aria-pressed={preset === days}
          onClick={() => { const next = { ...filters, ...auditDateRange(days) }; setFilters(next); setPreset(days); apply(next); }}>{label}</button>)}
      </div><span className="muted" id="audit-time-help">按发生时间倒序 · 日期包含当天 00:00 至次日 00:00 前</span></div>
      <div className="admin-list-toolbar"><Form className="admin-filter-fields" aria-label="系统操作日志筛选" onSubmit={submit} onReset={event => { event.preventDefault(); reset(); }}>
        <label className="field admin-field" htmlFor="audit-keyword">关键词<Input id="audit-keyword" name="q" value={filters.q} maxLength={200}
          placeholder="用户、操作、助手、对象 ID 或报错信息" onChange={event => setFilters({ ...filters, q: event.target.value })} /></label>
        <label className="field admin-field" htmlFor="audit-module">所属模块<Select id="audit-module" name="target_type" value={filters.target_type}
          onChange={event => setFilters({ ...filters, target_type: event.target.value })}><option value="">全部模块</option>{auditModules.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</Select></label>
        <label className="field admin-field" htmlFor="audit-result">执行结果<Select id="audit-result" name="result" value={filters.result}
          onChange={event => setFilters({ ...filters, result: event.target.value })}><option value="">全部结果</option><option value="success">成功</option><option value="failed">失败</option></Select></label>
        <label className="field admin-field" htmlFor="audit-date-from">开始日期<Input id="audit-date-from" name="date_from" type="date" value={filters.date_from}
          aria-invalid={!!rangeError} aria-describedby={rangeError ? "audit-range-error" : "audit-time-help"}
          onChange={event => { setPreset("custom"); setFilters({ ...filters, date_from: event.target.value }); }} /></label>
        <label className="field admin-field" htmlFor="audit-date-to">结束日期<Input id="audit-date-to" name="date_to" type="date" value={filters.date_to}
          aria-invalid={!!rangeError} aria-describedby={rangeError ? "audit-range-error" : "audit-time-help"}
          onChange={event => { setPreset("custom"); setFilters({ ...filters, date_to: event.target.value }); }} /></label>
        <div className="admin-filter-actions"><button className="button primary" type="submit" disabled={!!rangeError || state.loading}><Search size={16} aria-hidden="true" />查询</button>
          <button className="button secondary admin-reset-button" type="reset">重置</button></div>
      </Form></div>
      {rangeError && <p className="notice error" id="audit-range-error" role="alert">{rangeError}</p>}
      {state.error && <p className="notice error" role="alert">{state.error}<button type="button" className="button secondary small" onClick={state.reload}>重试</button></p>}
      {state.loading ? <p role="status" className="admin-list-loading">正在加载操作日志…</p> : state.data &&
        <DataTable label="系统操作日志" items={state.data.items.map(auditRow)} columns={columns} onSelect={setSelected} selectedId={selected?.id} />}
      <div className="admin-list-footer"><div className="admin-list-summary"><button type="button" className="button secondary small" disabled={state.loading} onClick={state.reload}><RefreshCw size={14} aria-hidden="true" />刷新日志</button>
        {state.data && <span>共 {total.toLocaleString()} 条操作记录</span>}</div>
        <nav className="admin-list-pagination" aria-label="操作日志分页"><button type="button" className="button secondary small" aria-label="上一页" disabled={page <= 1 || state.loading} onClick={() => setPage(page - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
          <span>第 {page} / {Math.max(1, Math.ceil(total / 20))} 页</span><button type="button" className="button secondary small" aria-label="下一页" disabled={page * 20 >= total || state.loading} onClick={() => setPage(page + 1)}><ChevronRight size={16} aria-hidden="true" /></button></nav>
      </div>
    </Panel>
    <AdminDrawer open={selected !== null} title="操作详情" onClose={() => setSelected(null)}>
      {detail.error && <p className="notice error" role="alert">{detail.error}<button type="button" className="button secondary small" onClick={detail.reload}>重试</button></p>}
      {detail.loading && <p role="status">正在加载操作详情…</p>}
      {event && eventRow && <div className="admin-page-stack"><Panel title={eventRow.operation_label}>
        <dl className="audit-detail-meta">{[
          ["操作时间", auditTime(event.created_time)], ["操作者", eventRow.actor_label], ["所属模块", eventRow.module_label],
          ...(eventDetails?.attempted_account ? [["登录账号", eventDetails.attempted_account]] : []),
          ["操作对象 ID", event.target_id || "—"], ["执行结果", event.result === "failed" ? "失败" : "成功"],
          ...(eventRow.assistant_label ? [["关联助手", eventRow.assistant_label]] : []),
          ...(event.session_id || eventDetails?.session_id ? [["会话编号", event.session_id || eventDetails?.session_id]] : []),
          ["请求地址", eventDetails?.path ? `${eventDetails.method} ${eventDetails.path}` : "历史记录未采集"],
          ["HTTP 状态码", eventDetails?.status_code ?? "—"], ["操作耗时", eventDetails?.duration_ms == null ? "—" : `${eventDetails.duration_ms} ms`],
          ["来源 IP", eventDetails?.client_ip || "—"], ["请求编号", event.request_id || "—"],
        ].map(([label, value]) => <div key={String(label)}><dt>{String(label)}</dt><dd>{String(value)}</dd></div>)}</dl>
        {!!failure && <p className="notice error">{typeof failure === "string" ? failure : JSON.stringify(failure)}</p>}
        {!!event.content && event.content !== event.title && <p className="audit-content">{String(event.content)}</p>}
      </Panel>
      {eventDetails?.parameters != null && <Panel title="操作参数"><JsonDetail title="请求内容" value={eventDetails.parameters} /></Panel>}
      {eventDetails?.output != null && <Panel title="执行摘要"><JsonDetail title="结果" value={eventDetails.output} /></Panel>}
      {Array.isArray(eventDetails?.tool_calls) && eventDetails.tool_calls.length > 0 && <Panel title="工具调用"><JsonDetail title="本轮调用记录" value={eventDetails.tool_calls} /></Panel>}
      {!!eventDetails?.traceback && <details className="audit-raw"><summary>错误堆栈</summary><pre className="admin-json">{String(eventDetails.traceback)}</pre></details>}
      {(eventDetails?.before_data != null || eventDetails?.after_data != null) && <Panel title="变更记录"><div className="audit-changes">
        <JsonDetail title="变更前" value={eventDetails?.before_data ?? "无（新建对象）"} /><JsonDetail title="变更后" value={eventDetails?.after_data ?? "无（已删除对象）"} />
      </div></Panel>}
      <details className="audit-raw"><summary>原始审计数据（已脱敏）</summary><JsonDetail title="事件数据" value={event} /></details>
      </div>}
    </AdminDrawer>
  </div>;
}
