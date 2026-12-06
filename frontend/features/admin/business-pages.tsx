"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Dialog, StatusBadge } from "../../components/ui";
import { api } from "../../lib/api";
import { orderUpdateBody } from "../../lib/booking";
import { dateTime, money, orderDetailRows, orderTypeLabels } from "../../lib/format";
import type { OrderType } from "../../lib/types";
import { AdminDrawer, AdminTabs, Panel } from "./admin-ui";
import { useAdminCanLeave } from "./admin-shell";
import { AdminForm, DataTable, JsonDetail, ListPanel, activeOptions, dateFilters, keywordFilter, save,
  useAdminAction, useAdminData, type AdminItem, type FieldSpec } from "./admin-data";

const userStatusOptions: [string, string][] = [["1", "已启用"], ["2", "已停用"]];
const roleOptions: [string, string][] = [["1", "管理员"], ["2", "普通用户"]];

const knowledgeFields: FieldSpec[] = [
  { name: "name", label: "知识库名称", required: true }, { name: "description", label: "描述", type: "textarea" },
  { name: "status", label: "状态", type: "select", options: activeOptions },
];

const documentStatus: Record<string, string> = { pending: "待处理", processing: "处理中", completed: "已完成", failed: "失败" };
type KnowledgeCounts = { document_count: number; indexed_count: number; failed_count: number; chunk_count: number };

function DocumentPreview({ documentId }: { documentId: string }) {
  const [page, setPage] = useState(1);
  const state = useAdminData<{ item: AdminItem; chunks: { chunk_index: number; content: string }[];
    pagination: { total: number } }>(`/admin/documents/${documentId}?page=${page}&page_size=5`);
  return <section className="stack" aria-label="文档分块预览">
    {state.loading && <p role="status">正在加载文档内容…</p>}
    {state.error && <p role="alert" className="notice error">{state.error}</p>}
    {state.data && <><p className="muted">共 {state.data.pagination.total} 个分块 · 第 {page} 页</p>
      {state.data.chunks.map(chunk => <div className="admin-detail-block stack" key={chunk.chunk_index}>
        <strong>分块 {chunk.chunk_index + 1}</strong><pre className="knowledge-chunk">{chunk.content}</pre>
      </div>)}
      {!state.data.chunks.length && <p className="empty-state">暂无可预览的分块，请先成功解析文档。</p>}
      <div className="toolbar"><button type="button" className="button secondary small" disabled={page <= 1} onClick={() => setPage(value => value - 1)}>上一页</button>
        <button type="button" className="button secondary small" disabled={page * 5 >= state.data.pagination.total} onClick={() => setPage(value => value + 1)}>下一页</button></div>
    </>}
  </section>;
}

function KnowledgeDocuments({ knowledgeId, onChanged, onBusyChange, onCountsChange }: { knowledgeId: string; onChanged: () => void;
  onBusyChange: (busy: boolean) => void; onCountsChange: (counts: KnowledgeCounts) => void }) {
  const state = useAdminData<{ items: AdminItem[] }>(`/admin/knowledge/${knowledgeId}/documents`);
  const action = useAdminAction();
  const formRef = useRef<HTMLFormElement>(null);
  const [previewId, setPreviewId] = useState<string | number | null>(null);
  useEffect(() => { onBusyChange(action.busy); return () => onBusyChange(false); }, [action.busy, onBusyChange]);
  useEffect(() => {
    if (state.data) onCountsChange({ document_count: state.data.items.length,
      indexed_count: state.data.items.filter(item => item.index_status === "completed").length,
      failed_count: state.data.items.filter(item => item.parse_status === "failed" || item.index_status === "failed").length,
      chunk_count: state.data.items.reduce((total, item) => total + Number(item.chunk_count), 0) });
  }, [state.data, onCountsChange]);
  function reload() { state.reload(); onChanged(); }
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const file = form.get("file") as File;
    const city = String(form.get("city") ?? "").trim();
    await action.run(async () => {
      if (!city) throw new Error("请填写所属城市。");
      if (!file.size || file.size > 20 * 1024 * 1024) throw new Error("文件不能为空，且不能超过 20 MB。");
      const result = await api<{ item: AdminItem }>(`/admin/knowledge/${knowledgeId}/documents?filename=${encodeURIComponent(file.name)}&city=${encodeURIComponent(city)}`,
        { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } });
      reload();
      if (result.item.parse_status === "failed" || result.item.index_status === "failed") throw new Error(String(result.item.error));
      formRef.current?.reset();
    }, "文档上传、解析和索引已完成。");
  }
  return <div className="stack">
    <form className="stack" ref={formRef} onSubmit={upload} aria-label="上传文档">
      <label className="field">本地文档<input type="file" name="file" accept=".md,.txt,.pdf,.docx" required /></label>
      <label className="field">所属城市（必填）<input type="text" name="city" maxLength={100} placeholder="例如：上海" required /></label>
      <p className="muted">支持 md、txt、pdf、docx，最大 20 MB。扫描 PDF 需要先进行 OCR。</p>
      <p className="muted">请填写资料所属城市，用于精确过滤，不从文件名推断。</p>
      <button className="button primary" disabled={action.busy}>{action.busy ? "正在处理…" : "上传并建立向量索引"}</button>
    </form>
    <button className="button secondary" disabled={action.busy || !state.data?.items.length} onClick={() => action.run(async () => {
      const result = await api<{ success: boolean; items: AdminItem[] }>(`/admin/knowledge/${knowledgeId}/rebuild`, { method: "POST" });
      reload();
      if (!result.success) throw new Error(`重建完成，${result.items.filter(item => item.index_status === "failed").length} 份文档失败，请查看文档错误后重试。`);
    }, "知识库全部文档的向量索引已重建。")}>重建整个知识库向量索引</button>
    {action.feedback}{state.error && <p role="alert" className="notice error">{state.error}</p>}
    {state.loading && <p role="status">正在读取文档…</p>}
    {state.data?.items.map(item => <div key={item.id} className="admin-detail-block stack">
      <strong>{String(item.name)}</strong><span>城市：{String(item.city || "未指定")} · 解析：{documentStatus[String(item.parse_status)] ?? String(item.parse_status)} · 向量索引：{documentStatus[String(item.index_status)] ?? String(item.index_status)} · {String(item.chunk_count)} 块</span>
      {!!item.error && <p className="notice error">{String(item.error)}</p>}
      <form className="toolbar" onSubmit={event => {
        event.preventDefault();
        const city = String(new FormData(event.currentTarget).get("city") ?? "").trim();
        void action.run(async () => {
          if (!city) throw new Error("请填写所属城市。");
          const result = await api<{ item: AdminItem }>(`/admin/documents/${item.id}/retry?city=${encodeURIComponent(city)}`, { method: "POST" });
          reload();
          if (result.item.parse_status === "failed" || result.item.index_status === "failed") throw new Error(String(result.item.error));
        }, "文档城市已保存，向量索引已重建。");
      }}>
        <label className="field">城市（必填）<input name="city" maxLength={100} defaultValue={String(item.city ?? "")} placeholder="例如：上海" required /></label>
        <button className="button secondary small" type="submit" disabled={action.busy}>保存城市并重建</button>
        <button className="button secondary small" type="button" aria-expanded={previewId === item.id} onClick={() => setPreviewId(previewId === item.id ? null : item.id)}>{previewId === item.id ? "收起内容" : "查看分块"}</button>
        <button className="button danger small" type="button" disabled={action.busy} onClick={() => {
          if (window.confirm(`确认删除文档“${item.name}”？`)) void action.run(async () => {
            await api(`/admin/documents/${item.id}`, { method: "DELETE" }); setPreviewId(null); reload();
          }, "文档已删除。");
        }}>删除文档</button>
      </form>
      {previewId === item.id && <DocumentPreview key={String(item.id) + String(item.updated_time)} documentId={String(item.id)} />}
    </div>)}
    {state.data?.items.length === 0 && <p className="empty-state">此知识库暂无文档。</p>}
  </div>;
}

function KnowledgeSearch({ knowledgeId }: { knowledgeId: string }) {
  const [result, setResult] = useState<AdminItem[] | null>(null);
  return <div className="admin-two-column"><Panel title="检索参数">
    <AdminForm label="知识库检索" fields={[{ name: "query", label: "检索问题", type: "textarea", required: true },
      { name: "city", label: "城市过滤", help: "填写上传资料时的城市名；留空时识别问题中已录入的城市。" },
      { name: "top_k", label: "返回条数（1–50）", type: "number", required: true }]} item={{ top_k: 5 }} submitLabel="执行检索" onSave={async data => {
      setResult(null);
      const response = await api<{ items: AdminItem[] }>(`/admin/knowledge/${knowledgeId}/search`, { method: "POST", body: JSON.stringify(data) }); setResult(response.items);
    }} />
  </Panel><Panel title="检索结果"><p className="muted">使用 Qdrant 向量检索，按知识库和城市过滤，评分为向量相似度。</p>
    {result === null ? <p className="empty-state">输入问题后执行检索，查看命中的资料内容。</p> : result.length ? result.map((item, index) => <article className="admin-detail-block stack" key={index}>
      <h3>{String(item.document_name)}</h3><p className="muted">城市：{String(item.city || "未指定")} · 分块 {Number(item.chunk_index) + 1} · 相似度 {Number(item.score).toFixed(4)}</p>
      <pre className="knowledge-chunk">{String(item.content)}</pre>
    </article>) : <p className="empty-state">暂无命中文本，请检查知识库状态、城市与文档索引。</p>}
  </Panel></div>;
}

export function KnowledgePage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [counts, setCounts] = useState<KnowledgeCounts | null>(null);
  const [version, setVersion] = useState(0);
  const canLeave = useAdminCanLeave();
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/knowledge/${selected.id}` : null);
  const item = detail.data?.item;
  const action = useAdminAction();
  function changed() { setVersion(value => value + 1); }
  function close() { if (!busy && !action.busy && canLeave()) { setCreating(false); setSelected(null); setCounts(null); } }
  const closeButton = <button type="button" className="button secondary" disabled={busy || action.busy} onClick={close}>{creating ? "取消" : "关闭"}</button>;
  async function saveKnowledge(data: Record<string, unknown>) {
    setBusy(true);
    try {
      const result = await save(selected ? `/admin/knowledge/${selected.id}` : "/admin/knowledge", data, selected ? "PUT" : "POST");
      changed();
      if (selected) detail.reload();
      else { setCreating(false); setSelected(result.item); }
    } finally { setBusy(false); }
  }
  return <div className="admin-page-stack">
    <Panel title="知识库列表" actions={<button className="button primary" type="button" onClick={() => { setSelected(null); setCreating(true); }}>新建知识库</button>}>
      <p className="muted">已启用且索引成功的城市资料默认供所有智能体共享，按用户咨询的城市检索，无需绑定智能体。</p>
      <ListPanel resource="knowledge" refreshKey={version} path="/admin/knowledge" title="知识库列表" filters={[keywordFilter,
      { name: "status", label: "状态", type: "select", options: [["", "全部状态"], ...activeOptions] }]}
      columns={[["name", "名称"], ["id", "ID"], ["description", "描述"], ["document_count", "文档数"], ["status", "状态"], ["updated_time", "更新时间"]]}
      selectedId={selected?.id} onSelect={item => setSelected(item)} />
    </Panel>
    {(creating || selected) && <Dialog open title={creating ? "新建知识库" : `知识库详情 · ${item?.name ?? selected?.name ?? ""}`} onClose={close} className={creating ? "knowledge-dialog knowledge-create-dialog" : "knowledge-dialog"}>
      {busy && <p role="status" className="notice">正在处理，请稍候…</p>}
      {creating ? <AdminForm label="新建知识库" fields={knowledgeFields} item={{ status: "active" }} submitLabel="创建知识库" onSave={saveKnowledge} actions={closeButton} />
        : detail.loading ? <p role="status">正在加载知识库详情…</p>
        : detail.error ? <div className="stack"><p role="alert" className="notice error">{detail.error}</p><button className="button secondary" onClick={detail.reload}>重试</button></div>
        : item && <AdminTabs label="知识库栏目" disabled={busy || action.busy} items={[
      { title: "知识库", content: <Panel title="知识库配置">
        <p className="muted">{String((counts ?? item).document_count)} 份文档 · {String((counts ?? item).indexed_count)} 份已索引 · {String((counts ?? item).failed_count)} 份失败 · {String((counts ?? item).chunk_count)} 个分块</p>
        <p className="muted">创建时间：{dateTime(String(item.created_time))} · 更新时间：{dateTime(String(item.updated_time))}</p>
        <AdminForm key={String(item.id) + String(item.updated_time)} label="知识库配置" fields={knowledgeFields} item={item} onSave={saveKnowledge} actions={<>
        <button type="button" className="button secondary danger-text" disabled={busy || action.busy} onClick={() => {
          if (window.confirm("确认删除知识库及其中全部文档和索引？")) void action.run(async () => {
            await api(`/admin/knowledge/${item.id}`, { method: "DELETE" }); setSelected(null); setCounts(null); changed();
          }, "知识库已删除。");
        }}>删除知识库</button>{closeButton}</>} />{action.feedback}
      </Panel> },
      { title: "文档", content: <Panel title="文档解析与索引"><KnowledgeDocuments key={String(item.id)} knowledgeId={String(item.id)} onChanged={changed} onBusyChange={setBusy} onCountsChange={setCounts} /><div className="admin-form-actions">{closeButton}</div></Panel> },
      { title: "检索测试", content: <div className="stack"><KnowledgeSearch key={String(item.id)} knowledgeId={String(item.id)} /><div className="admin-form-actions">{closeButton}</div></div> },
    ]} />
      }
    </Dialog>}
  </div>;
}

export function UsersPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const [version, setVersion] = useState(0);
  const detail = useAdminData<{ item: AdminItem; orders: AdminItem[] }>(selected ? `/admin/users/${selected.id}` : null);
  return <div className="admin-page-stack"><Panel title="用户列表">
    <ListPanel key={version} path="/admin/users" title="用户列表" selectedId={selected?.id} onSelect={setSelected}
      filters={[keywordFilter, { name: "status", label: "账号状态", type: "select", options: [["", "全部状态"], ...userStatusOptions] },
        { name: "role", label: "角色", type: "select", options: [["", "全部角色"], ...roleOptions] }]}
      columns={[["username", "账号"], ["id", "用户 ID"], ["status", "状态"], ["roles", "角色"], ["created_time", "创建时间"]]} />
  </Panel><AdminDrawer open={selected !== null} title="用户详情" onClose={() => setSelected(null)}><div className="admin-page-stack"><Panel title="账号与权限">
    {detail.error && <p role="alert" className="notice error">{detail.error}</p>}
    {detail.loading && <p>正在加载…</p>}
    {detail.data ? <AdminForm key={String(selected?.id) + version} label="用户状态与角色" item={detail.data.item}
      fields={[{ name: "username", label: "账号", readOnly: true }, { name: "status", label: "账号状态", type: "select", options: userStatusOptions },
        { name: "roles", label: "角色", type: "select", options: roleOptions }, { name: "reason", label: "变更原因", type: "textarea" }]}
      submitLabel="保存状态与角色" onSave={async data => { await save(`/admin/users/${selected!.id}`, { ...data, status: Number(data.status), roles: Number(data.roles) }); detail.reload(); setVersion(value => value + 1); }} /> : !detail.loading && <p>请先选择用户。</p>}
  </Panel><Panel title="关联订单">{detail.data ? <DataTable label="关联订单" items={detail.data.orders}
    columns={[["order_no", "订单号"], ["order_type", "类型"], ["status", "状态"], ["created_time", "创建时间"]]} /> : <p>请先选择用户。</p>}</Panel></div></AdminDrawer></div>;
}

export function OrdersPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/orders/${selected.id}` : null);
  const action = useAdminAction();
  const item = detail.data?.item;
  const orderType = item?.order_type as OrderType;
  const transport = orderType === "flight" || orderType === "train";
  const hotel = orderType === "hotel";
  const train = orderType === "train";
  const orderDetail = item?.detail && typeof item.detail === "object" && !Array.isArray(item.detail)
    ? item.detail as Record<string, unknown> : null;
  const changeFields: FieldSpec[] = transport ? [
    { name: train ? "new_train_id" : "new_flight_id", label: train ? "新火车产品 ID" : "新航班产品 ID", type: "number", required: true },
    { name: "passengers", label: train ? "乘车人姓名" : "乘机人姓名", type: "textarea", help: "每行一位，也可用顿号分隔。留空沿用原名单。" },
  ] : [
    { name: "start_date", label: hotel ? "入住日期" : "取车日期", type: "date", required: true },
    { name: "end_date", label: hotel ? "退房日期" : "还车日期", type: "date", required: true },
    ...(hotel ? [
      { name: "room_count", label: "房间数", type: "number" as const },
      { name: "adult_count", label: "成人数", type: "number" as const },
      { name: "child_count", label: "儿童数", type: "number" as const },
      { name: "guest_names", label: "入住人姓名", type: "textarea" as const, help: "每行一位，也可用顿号分隔。留空沿用原名单。" },
    ] : []),
  ];
  return <div className="admin-page-stack"><Panel title="全平台订单">
    <ListPanel path="/admin/orders" title="全平台订单" selectedId={selected?.id} onSelect={setSelected}
      filters={[keywordFilter, { name: "user_id", label: "用户 ID", type: "number" },
        { name: "order_type", label: "订单类型", type: "select", options: [["", "全部类型"], ...Object.entries(orderTypeLabels)] },
        { name: "status", label: "状态", type: "select", options: [["", "全部状态"], ["1", "待审批"], ["2", "预订中"], ["3", "已确认"], ["4", "已取消"], ["5", "失败"]] }, ...dateFilters]}
      columns={[["order_no", "订单号"], ["username", "用户"], ["order_type", "类型"], ["total_amount", "金额"], ["status", "订单状态"], ["created_time", "创建时间"]]} />
  </Panel><AdminDrawer open={selected !== null} title="订单详情" onClose={() => setSelected(null)}><Panel title={String(selected?.order_no ?? "业务详情")}>
    {detail.error && <p role="alert" className="notice error">{detail.error}</p>}{detail.loading && <p>正在加载…</p>}
    {item ? <><div className="admin-order-summary"><StatusBadge status={item.status as number} />
      <strong>{item.total_amount != null && Number.isFinite(Number(item.total_amount)) ? money(Number(item.total_amount)) : "金额暂未提供"}</strong></div>
      <dl className="detail-grid">{orderDetailRows({ order_type: String(item.order_type),
        detail: orderDetail,
        booking_snapshot: item.booking_snapshot,
      }).map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      <details className="admin-technical-details"><summary>更多订单与变更信息</summary><div className="stack">
        <JsonDetail title="订单信息" value={{ order_no: item.order_no, user: item.user, total_amount: item.total_amount, detail: item.detail }} />
        <JsonDetail title="变更申请" value={item.change_requests} />
      </div></details><p className="muted">管理操作创建原用户的审批申请，通过后执行供应商操作。</p><div className="toolbar">
      <button className="button danger" disabled={action.busy || ![1, 2, 3].includes(Number(item.status))} onClick={() => {
        if (window.confirm("确认发起订单取消审批？")) void action.run(async () => {
          await api(`/admin/orders/${item.id}/cancel-request`, { method: "POST" }); detail.reload();
        }, "取消审批申请已创建。");
      }}>申请取消</button>
    </div>{action.feedback}
      {Number(item.status) === 3 && !action.busy &&
        <AdminForm key={item.id} label="订单变更申请" submitLabel="发起变更审批" fields={changeFields}
          item={{
            start_date: String(orderDetail?.checkin_date ?? orderDetail?.pickup_at ?? "").slice(0, 10),
            end_date: String(orderDetail?.checkout_date ?? orderDetail?.return_at ?? "").slice(0, 10),
          }}
          onSave={async data => {
            await api(`/admin/orders/${item.id}/update-request`, { method: "POST", body: JSON.stringify(orderUpdateBody(orderType, data)) });
            detail.reload();
          }} />}
    </> : !detail.loading && <p>请先选择订单。</p>}
  </Panel></AdminDrawer></div>;
}

export function AuditPage() {
  const [selected, setSelected] = useState<AdminItem | null>(null);
  const detail = useAdminData<{ item: AdminItem }>(selected ? `/admin/audit/${selected.id}` : null);
  return <div className="admin-page-stack"><Panel title="事件列表"><ListPanel path="/admin/audit" title="审计事件" onSelect={setSelected} selectedId={selected?.id}
    filters={[...dateFilters, { name: "actor_id", label: "操作者 ID", type: "number" },
      { name: "category", label: "事件类别", type: "select", options: [["", "全部类别"], ["configuration", "配置变更"], ["order", "订单操作"], ["approval", "审批"], ["tool_error", "工具错误"]] },
      { name: "target_type", label: "对象类型" }, { name: "result", label: "执行结果", type: "select", options: [["", "全部结果"], ["success", "成功"], ["failed", "失败"]] }]}
    columns={[["created_time", "时间"], ["actor_name", "操作者"], ["log_type", "类型"], ["action", "动作"], ["target_type", "对象类型"], ["target_id", "对象 ID"], ["result", "执行结果"], ["title", "标题"]]} />
  </Panel><AdminDrawer open={selected !== null} title="事件详情" onClose={() => setSelected(null)}><Panel title="审计事件">{detail.error && <p className="notice error" role="alert">{detail.error}</p>}
    {detail.data ? <div className="admin-details-grid"><JsonDetail title="业务事件" value={{ ...detail.data.item, details: undefined }} />
      <JsonDetail title="变更前" value={(detail.data.item.details as Record<string, unknown> | null)?.before_data} /><JsonDetail title="变更后" value={(detail.data.item.details as Record<string, unknown> | null)?.after_data} /><JsonDetail title="上下文" value={detail.data.item.details} /></div>
      : <p>{detail.loading ? "正在加载…" : "请先选择审计事件。"}</p>}</Panel></AdminDrawer></div>;
}
