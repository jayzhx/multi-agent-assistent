"use client";

import { Form, Input } from "../../components/form";

import { useId, useRef, useState, type ChangeEvent } from "react";
import { Dialog, Notice, Spinner } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import { DataTable, useAdminData } from "./admin-data";
import { useAdminDraft } from "./admin-shell";
import { Panel } from "./admin-ui";

type VectorSync = { status: "pending" | "completed" | "failed"; indexed?: number; removed?: number; message?: string };
type ImportResult = {
  valid: boolean;
  dry_run: boolean;
  summary: { total: number; created: number; updated: number; by_type: Record<"flight" | "hotel" | "car", number> };
  items: { sheet: string; row: number; product_code: string; product_type: string; product_id: number | null; action: string }[];
  ignored_sheets: string[];
  warnings: string[];
  vector_sync?: VectorSync | null;
};
type ImportIssue = { sheet: string; row: number; field: string; message: string };
type ImportHistoryResult = {
  items: { id: number; created_time: string; actor_name: string | null; result: string;
    details: { after_data?: { filename?: string; summary?: ImportResult["summary"]; vector_sync?: VectorSync } } }[];
  pagination: { total: number; page: number; page_size: number };
};
const productTypes: Record<string, string> = { flight: "航班", hotel: "酒店", car: "租车" };
const pageSize = 20;

function ImportHistory({ refreshKey }: { refreshKey: number }) {
  const [page, setPage] = useState(1);
  const history = useAdminData<ImportHistoryResult>(`/admin/audit?target_type=products&page=${page}&page_size=${pageSize}`, refreshKey);
  const total = history.data?.pagination.total ?? 0;
  const items = history.data?.items.map(item => ({
    id: item.id, created_time: item.created_time, actor_name: item.actor_name, result: item.result,
    filename: item.details?.after_data?.filename,
    total_count: item.details?.after_data?.summary?.total,
    created_count: item.details?.after_data?.summary?.created,
    updated_count: item.details?.after_data?.summary?.updated,
    vector_sync: item.details?.after_data?.vector_sync?.status === "completed" ? "已同步" : "未同步",
  })) ?? [];
  return <Panel title="导入记录">
    {history.error && <Notice>{history.error}</Notice>}
    {history.loading ? <Spinner label="正在加载导入记录…" /> : history.data && <DataTable label="产品导入记录" items={items} columns={[
      ["filename", "导入文件"], ["created_time", "导入时间"], ["actor_name", "操作人"], ["total_count", "产品总数"],
      ["created_count", "新增"], ["updated_count", "更新"], ["result", "入库状态"], ["vector_sync", "向量同步"],
    ]} />}
    <div className="toolbar"><div className="card-actions">
      <button type="button" className="button secondary small" disabled={history.loading} onClick={history.reload}>刷新记录</button>
      {history.data && <span>共 {total} 条记录 · 第 {page} / {Math.max(1, Math.ceil(total / pageSize))} 页</span>}
    </div><div className="card-actions">
      <button type="button" className="button secondary small" disabled={page <= 1 || history.loading} onClick={() => setPage(value => value - 1)}>上一页</button>
      <button type="button" className="button secondary small" disabled={!history.data || page * pageSize >= total || history.loading} onClick={() => setPage(value => value + 1)}>下一页</button>
    </div></div>
  </Panel>;
}

function isImportIssue(value: unknown): value is ImportIssue {
  if (!value || typeof value !== "object") return false;
  const issue = value as Record<string, unknown>;
  return typeof issue.sheet === "string" && typeof issue.row === "number" && typeof issue.field === "string" && typeof issue.message === "string";
}

function ImportSummary({ result }: { result: ImportResult }) {
  return <div className="stack">
    <dl className="product-import-summary">
      {([["产品总数", result.summary.total], [result.dry_run ? "预计新增" : "已新增", result.summary.created],
        [result.dry_run ? "预计更新" : "已更新", result.summary.updated]] as const).map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
    <p className="muted">航班 {result.summary.by_type.flight} 条 · 酒店 {result.summary.by_type.hotel} 条 · 租车 {result.summary.by_type.car} 条</p>
  </div>;
}

function ImportReport({ result }: { result: ImportResult }) {
  const [page, setPage] = useState(1);
  const syncFailed = result.vector_sync?.status === "failed";
  const items = result.items.slice((page - 1) * pageSize, page * pageSize).map(item => ({
    ...item, id: `${item.sheet}:${item.row}`, product_type: productTypes[item.product_type] ?? item.product_type,
    action: item.action === "created" ? (result.dry_run ? "预计新增" : "已新增") : (result.dry_run ? "预计更新" : "已更新"),
  }));
  return <Panel title={result.dry_run ? "预校验结果" : "导入结果"}>
    <Notice kind={result.dry_run ? "info" : syncFailed ? "warning" : "success"}>{result.dry_run ? "预校验通过，尚未写入数据库。请核对处理明细后确认入库。"
      : syncFailed ? "产品已入库，但向量同步失败。请按下方提示重试。" : "产品已成功入库，已有产品编码的对应资料已更新。"}</Notice>
    <ImportSummary result={result} />
    {result.vector_sync?.status === "completed" && <p>向量同步完成：已索引 {result.vector_sync.indexed ?? 0} 条启用产品，已处理 {result.vector_sync.removed ?? 0} 条停用产品的索引清理。</p>}
    {(result.warnings ?? []).map((warning, index) => <Notice key={index} kind="warning">{warning}</Notice>)}
    {!!result.ignored_sheets?.length && <p className="muted">以下说明表不作为产品导入：{result.ignored_sheets.join("、")}。</p>}
    <DataTable label={result.dry_run ? "预校验产品明细" : "产品入库明细"} items={items} columns={[
      ["sheet", "工作表"], ["row", "Excel 行号"], ["product_code", "产品编码"], ["product_type", "类型"], ["action", "处理方式"], ["product_id", "数据库 ID"],
    ]} />
    <div className="toolbar"><span>共 {result.items.length} 条 · 第 {page} / {Math.max(1, Math.ceil(result.items.length / pageSize))} 页</span>
      <div className="card-actions"><button type="button" className="button secondary small" disabled={page <= 1} onClick={() => setPage(value => value - 1)}>上一页</button>
        <button type="button" className="button secondary small" disabled={page * pageSize >= result.items.length} onClick={() => setPage(value => value + 1)}>下一页</button></div>
    </div>
  </Panel>;
}

export function ProductsPage() {
  const id = useId();
  const markDirty = useAdminDraft(id);
  const inputRef = useRef<HTMLInputElement>(null);
  const locked = useRef(false);
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<"idle" | "validating" | "importing">("idle");
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState("");
  const [issues, setIssues] = useState<ImportIssue[]>([]);
  const [errorCount, setErrorCount] = useState(0);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [historyRevision, setHistoryRevision] = useState(0);
  const busy = phase !== "idle";
  const report = result ?? preview;

  function clearResults() {
    setPreview(null); setResult(null); setError(""); setIssues([]); setErrorCount(0); setConfirmOpen(false);
  }

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    if (locked.current) return;
    clearResults(); setFile(null); markDirty(false);
    const selected = event.currentTarget.files?.[0];
    if (!selected) return;
    if (!/\.xlsx$/i.test(selected.name)) { setError("仅支持 .xlsx 文件，请使用产品导入模板。"); return; }
    if (!selected.size || selected.size > 20 * 1024 * 1024) { setError("文件不能为空，且不能超过 20 MB。"); return; }
    setFile(selected); markDirty();
  }

  async function execute(dryRun: boolean) {
    if (locked.current || !file || (!dryRun && (!preview || !confirmOpen))) return;
    locked.current = true;
    setPhase(dryRun ? "validating" : "importing");
    setError(""); setIssues([]); setErrorCount(0);
    if (dryRun) { setPreview(null); setResult(null); markDirty(); }
    try {
      const params = new URLSearchParams({ filename: file.name, dry_run: String(dryRun) });
      const response = await api<ImportResult>(`/admin/products/import?${params}`, {
        method: "POST", body: file, headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
      });
      if (response.valid !== true || response.dry_run !== dryRun || !response.summary?.by_type || !Array.isArray(response.items))
        throw new Error("服务返回的导入结果不完整，请核对后重试。");
      if (dryRun) setPreview(response);
      else { setResult(response); setPreview(null); markDirty(false); }
    } catch (failure) {
      setPreview(null); setResult(null);
      const uncertain = !dryRun && (!(failure instanceof ApiError) || failure.status === 0 || failure.status >= 500);
      setError(errorMessage(failure) + (uncertain ? " 导入结果尚未确认，请先查看审计日志，再重新预校验。" : ""));
      const details = failure instanceof ApiError && failure.details && typeof failure.details === "object" && !Array.isArray(failure.details)
        ? failure.details as Record<string, unknown> : null;
      const rows = Array.isArray(details?.errors) ? details.errors.filter(isImportIssue) : [];
      setIssues(rows);
      setErrorCount(typeof details?.error_count === "number" ? details.error_count : rows.length);
    } finally {
      locked.current = false; setPhase("idle"); setConfirmOpen(false);
      if (!dryRun) setHistoryRevision(value => value + 1);
    }
  }

  return <div className="admin-page-stack product-import-page">
    <ol className="product-import-steps" aria-label="产品导入进度">
      {["选择文件", "预校验", "确认入库"].map((label, index) => {
        const current = result ? 4 : preview || phase === "importing" ? 3 : file ? 2 : 1;
        return <li key={label} aria-current={current === index + 1 ? "step" : undefined}
          data-state={current > index + 1 ? "complete" : current === index + 1 ? "current" : "upcoming"}>
          <span className="import-step-number" aria-hidden="true">{index + 1}</span><span>{label}</span>
        </li>;
      })}
    </ol>
    <Panel title="导入产品" description="选择 Excel → 预校验 → 确认入库并同步向量。已有产品编码会更新相应产品资料。">
      <Form className="stack" aria-label="产品文件预校验" onSubmit={event => { event.preventDefault(); void execute(true); }}>
        <div className="field admin-field"><label htmlFor={id}>产品 Excel 文件</label>
          <Input ref={inputRef} id={id} type="file" accept=".xlsx" required disabled={busy} onChange={chooseFile} aria-describedby={id + "-help"} />
          <small className="muted" id={id + "-help"}>支持 .xlsx，最大 20 MB，每次最多 5000 条产品。保留模板的三张产品表和原有列名。</small>
        </div>
        {file && <p className="muted">已选择：{file.name}（{(file.size / 1024).toFixed(1)} KB）</p>}
        <div className="toolbar"><div className="card-actions">
          <button className="button primary" type="submit" disabled={!file || busy}>{phase === "validating" ? <Spinner label="正在预校验…" /> : report ? "重新预校验" : "开始预校验"}</button>
          <button className="button secondary" type="button" disabled={busy || (!file && !error)} onClick={() => {
            if (locked.current) return;
            setFile(null); clearResults(); markDirty(false);
            if (inputRef.current) inputRef.current.value = "";
          }}>重置</button>
        </div><a className="button secondary" href="/product-import-template.xlsx" download>下载产品模板</a></div>
      </Form>
    </Panel>
    {error && <Notice>{error}</Notice>}
    {!!issues.length && <Panel title="校验错误">
      <p>共 {errorCount} 项错误{errorCount > issues.length ? `，以下显示前 ${issues.length} 项` : ""}。请修正文件后重新预校验。</p>
      <DataTable label="产品导入错误明细" items={issues.map((issue, index) => ({ ...issue, id: index }))} columns={[
        ["sheet", "工作表"], ["row", "Excel 行号"], ["field", "字段"], ["message", "原因"],
      ]} />
    </Panel>}
    {report && <ImportReport key={report.dry_run ? "preview" : "imported"} result={report} />}
    {preview && <div className="toolbar"><p className="muted">已核对预校验结果？确认后会在一个事务中写入数据库。</p>
      <button type="button" className="button primary" disabled={busy} onClick={() => setConfirmOpen(true)}>确认导入 {preview.summary.total} 条产品</button></div>}
    {result && <Notice kind="info">启停状态按文件保留；只有启用产品会进入产品检索。更新和停用会自动同步对应索引。</Notice>}
    <ImportHistory refreshKey={historyRevision} />
    {confirmOpen && preview && <Dialog open title="确认导入产品" onClose={() => { if (!locked.current) setConfirmOpen(false); }}>
      <div className="stack"><p>即将导入文件：{file?.name}</p><ImportSummary result={preview} />
        <Notice kind="warning">已有编码的产品资料将被更新。数据库写入失败时整批回滚；入库成功后自动同步向量，同步失败可重新导入同一文件重试。</Notice>
        {phase === "importing" && <Spinner label="正在入库并同步向量，请勿重复提交…" />}
        <div className="card-actions"><button type="button" className="button secondary" disabled={busy} onClick={() => setConfirmOpen(false)}>取消</button>
          <button type="button" className="button primary" disabled={busy} onClick={() => { void execute(false); }}>{phase === "importing" ? "正在入库并同步…" : "确认入库"}</button></div>
      </div>
    </Dialog>}
  </div>;
}
